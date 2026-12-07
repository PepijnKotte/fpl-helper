"""Expected points (xP) per player per gameweek.

The model works in four steps, as described in PLAN.md:

1. Team strength. For every team an attack and a defence rating, from the xG
   it created and conceded, corrected for the opponents and for home or away.
   Recent matches count more than old ones.
2. Player rates. Per player his xG, xA, saves, bonus, yellow cards per 90
   minutes and how often he reaches the defensive contribution threshold.
   With few minutes the rate is pulled towards the average of his position.
3. Expected minutes. From his last matches: the average minutes, the chance he
   plays at all and the chance he plays 60 minutes or more. Injury news lowers
   these.
4. Points. The rates are scaled to the opponent and turned into points with the
   FPL scoring rules of this season. A double gameweek adds up both matches,
   a blank gameweek gives zero.
"""

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from fpl.history import from_live

DEFCON_THRESHOLD = {"DEF": 10, "MID": 12, "FWD": 12}  # not in game_config, checked against live data 2026/27
SAVES_PER_POINT = 3
DEFAULT_AVG_XG = 1.35
DEFAULT_HOME_FACTOR = 1.08
BONUS_FIT_MIN_PLAYERS = 10


@dataclass(frozen=True)
class Scoring:
    short_play: int = 1
    long_play: int = 2
    goals: dict = field(default_factory=lambda: {"GKP": 10, "DEF": 6, "MID": 5, "FWD": 4})
    assists: int = 3
    clean_sheets: dict = field(default_factory=lambda: {"GKP": 4, "DEF": 4, "MID": 1, "FWD": 0})
    goals_conceded: dict = field(default_factory=lambda: {"GKP": -1, "DEF": -1, "MID": 0, "FWD": 0})
    saves: int = 1
    defcon: dict = field(default_factory=lambda: {"GKP": 0, "DEF": 2, "MID": 2, "FWD": 2})
    yellow: int = -1

    @classmethod
    def from_bootstrap(cls, bootstrap: dict) -> "Scoring":
        s = bootstrap["game_config"]["scoring"]
        return cls(
            short_play=s["short_play"],
            long_play=s["long_play"],
            goals=s["goals_scored"],
            assists=s["assists"],
            clean_sheets=s["clean_sheets"],
            goals_conceded=s["goals_conceded"],
            saves=s["saves"],
            defcon=s["defensive_contribution"],
            yellow=s["yellow_cards"],
        )


@dataclass(frozen=True)
class Settings:
    half_life: float = 8.0  # after this many gameweeks a match counts half
    team_prior_matches: float = 4.0  # pulls team ratings towards average early in the season
    player_prior_minutes: float = 360.0  # pulls player rates towards the position average
    bonus_prior_minutes: float = 1800.0  # bonus is noisy: pulled harder towards what his xG and xA suggest
    defcon_prior_matches: float = 4.0
    recent_matches: int = 6  # matches used for expected minutes
    minutes_half_life: float = 2.0
    # Also a regular starter misses matches without news: a knock, rest, an early substitution.
    # So the minutes from his recent matches are multiplied by these factors.
    # Fitted on GW5-21 of 2025/26 and checked on GW22-38.
    minutes_factor: float = 0.94
    p60_factor: float = 0.92
    p_any_factor: float = 0.95


@dataclass
class Model:
    avg_xg: float
    home_factor: float
    attack: dict[int, float]
    defence: dict[int, float]
    players: pd.DataFrame  # index player_id
    scoring: Scoring


def _weights(gw: pd.Series, before_gw: int, half_life: float) -> pd.Series:
    return 0.5 ** ((before_gw - 1 - gw) / half_life)


def team_matches(history: pd.DataFrame) -> pd.DataFrame:
    """Per team per single-match gameweek: opponent, home, xG for and xG against."""
    single = history[history["n_fixtures"] == 1]
    tm = (
        single.groupby(["team_id", "gw"])
        .agg(xg_for=("xg", "sum"), opponent_id=("opponent_id", "first"), home=("home", "first"))
        .reset_index()
    )
    against = tm[["team_id", "gw", "xg_for"]].rename(columns={"team_id": "opponent_id", "xg_for": "xg_against"})
    return tm.merge(against, on=["opponent_id", "gw"], how="inner")


def fit_teams(history: pd.DataFrame, before_gw: int, settings: Settings) -> tuple[float, float, dict, dict]:
    tm = team_matches(history)
    if tm.empty:
        return DEFAULT_AVG_XG, DEFAULT_HOME_FACTOR, {}, {}
    w = _weights(tm["gw"], before_gw, settings.half_life)
    avg = float((w * tm["xg_for"]).sum() / w.sum())

    home, away = tm["home"] == True, tm["home"] == False  # noqa: E712 (nullable boolean)
    home_xg = (w[home] * tm.loc[home, "xg_for"]).sum() / max(w[home].sum(), 1e-9)
    away_xg = (w[away] * tm.loc[away, "xg_for"]).sum() / max(w[away].sum(), 1e-9)
    home_factor = float(np.clip(math.sqrt(home_xg / away_xg), 1.0, 1.2)) if away_xg > 0 else DEFAULT_HOME_FACTOR
    hf = np.where(tm["home"] == True, home_factor, 1 / home_factor)  # noqa: E712

    teams = sorted(set(tm["team_id"]))
    attack = pd.Series(1.0, index=teams)
    defence = pd.Series(1.0, index=teams)
    k = settings.team_prior_matches * avg
    # Alternate between attack and defence so each is corrected for the other side's strength.
    for _ in range(10):
        expected_for = avg * tm["opponent_id"].map(defence).fillna(1.0) * hf
        attack = ((w * tm["xg_for"]).groupby(tm["team_id"]).sum() + k) / (
            (w * expected_for).groupby(tm["team_id"]).sum() + k
        )
        expected_against = avg * tm["opponent_id"].map(attack).fillna(1.0) / hf
        defence = ((w * tm["xg_against"]).groupby(tm["team_id"]).sum() + k) / (
            (w * expected_against).groupby(tm["team_id"]).sum() + k
        )
    return avg, home_factor, attack.to_dict(), defence.to_dict()


def _bonus_prior(per_player: pd.DataFrame, position_avg: pd.Series) -> pd.Series:
    """Expected bonus per 90 from xG and xA per 90: a least squares fit per position, weighted by minutes.

    The fit uses each player's own rates, the prediction the rates pulled towards the
    position average (xg90, xa90). With too few players it falls back to the position average.
    """
    prior = per_player["position"].map(position_avg).astype(float)
    for position, group in per_player.groupby("position"):
        fitted = group[group["minutes"] > 90]
        if len(fitted) < BONUS_FIT_MIN_PLAYERS:
            continue
        minutes = fitted["minutes"].to_numpy(dtype=float)
        x = np.c_[np.ones(len(fitted)), fitted["xg"] / minutes * 90, fitted["xa"] / minutes * 90]
        y = (fitted["bonus"] / minutes * 90).to_numpy(dtype=float)
        weight = np.sqrt(minutes)
        beta = np.linalg.lstsq(x * weight[:, None], y * weight, rcond=None)[0]
        prior[group.index] = np.clip(beta[0] + beta[1] * group["xg90"] + beta[2] * group["xa90"], 0.0, None)
    return prior


def _calibrate_minutes(per_player: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    """Multiply the minutes from recent matches by the factors of Settings, and keep the originals."""
    out = per_player.copy()
    for column, factor in (("exp_minutes", settings.minutes_factor), ("p60", settings.p60_factor),
                           ("p_any", settings.p_any_factor)):
        out[f"{column}_recent"] = per_player[column]
        out[column] = per_player[column] * factor
    return out


def fit_players(history: pd.DataFrame, before_gw: int, settings: Settings) -> pd.DataFrame:
    h = history.copy()
    h["w"] = _weights(h["gw"], before_gw, settings.half_life)
    rates = ["xg", "xa", "saves", "bonus", "yellow"]

    # Rates per 90 minutes, pulled towards the position average with prior minutes.
    sums = h[["player_id", "minutes", *rates]].copy()
    sums[["minutes", *rates]] = sums[["minutes", *rates]].mul(h["w"], axis=0)
    per_player = sums.groupby("player_id").sum()
    latest = h.sort_values("gw").groupby("player_id")[["team_id", "position"]].last()
    per_player = per_player.join(latest)

    totals = h.groupby("position")[["minutes", *rates]].sum()
    prior90 = totals[rates].div(totals["minutes"].clip(lower=1), axis=0) * 90
    m0 = settings.player_prior_minutes
    for rate in rates:
        prior = per_player["position"].map(prior90[rate])
        per_player[f"prior_{rate}90"] = prior
        per_player[f"{rate}90"] = (per_player[rate] + prior / 90 * m0) / (per_player["minutes"] + m0) * 90

    # Bonus depends a lot on a few matches, so the player's own bonus is pulled towards
    # the bonus that players with his xG and xA get, with more prior minutes than the other rates.
    mb = settings.bonus_prior_minutes
    prior = _bonus_prior(per_player, prior90["bonus"])
    per_player["prior_bonus90"] = prior
    per_player["bonus90"] = (per_player["bonus"] + prior / 90 * mb) / (per_player["minutes"] + mb) * 90

    # Defensive contribution: share of 60+ minute single matches that reached the threshold.
    single60 = h[(h["n_fixtures"] == 1) & (h["minutes"] >= 60) & h["position"].isin(DEFCON_THRESHOLD)].copy()
    single60["hit"] = (single60["defcon"] >= single60["position"].map(DEFCON_THRESHOLD)).astype(float)
    prior_hit = single60.groupby("position")["hit"].mean()
    hits = (single60["hit"] * single60["w"]).groupby(single60["player_id"]).sum()
    trials = single60["w"].groupby(single60["player_id"]).sum()
    kd = settings.defcon_prior_matches
    position_prior = per_player["position"].map(prior_hit).fillna(0.0)
    per_player["defcon_hits"] = hits.reindex(per_player.index).fillna(0)
    per_player["defcon_matches"] = trials.reindex(per_player.index).fillna(0)
    per_player["prior_defcon_rate"] = position_prior
    per_player["defcon_rate"] = (per_player["defcon_hits"] + position_prior * kd) / (per_player["defcon_matches"] + kd)

    # Expected minutes from the most recent matches, latest counts most.
    recent = h.sort_values("gw").groupby("player_id").tail(settings.recent_matches).copy()
    recent["mins"] = recent["minutes"] / recent["n_fixtures"]
    recent["age"] = recent.groupby("player_id")["gw"].rank(ascending=False) - 1
    recent["rw"] = 0.5 ** (recent["age"] / settings.minutes_half_life)
    rw_sum = recent.groupby("player_id")["rw"].sum()
    per_player["exp_minutes"] = (recent["mins"] * recent["rw"]).groupby(recent["player_id"]).sum() / rw_sum
    per_player["p60"] = ((recent["mins"] >= 60) * recent["rw"]).groupby(recent["player_id"]).sum() / rw_sum
    per_player["p_any"] = ((recent["mins"] > 0) * recent["rw"]).groupby(recent["player_id"]).sum() / rw_sum
    per_player = _calibrate_minutes(per_player, settings)

    keep = ["team_id", "position", *[f"{r}90" for r in rates], "defcon_rate", "exp_minutes", "p60", "p_any"]
    # The numbers behind the rates, for the explanation per player in the app.
    per_player = per_player.rename(columns={c: f"w_{c}" for c in ["minutes", *rates]})
    explain = [*[f"w_{c}" for c in ["minutes", *rates]], *[f"prior_{r}90" for r in rates], "defcon_hits",
               "defcon_matches", "prior_defcon_rate", "exp_minutes_recent", "p60_recent", "p_any_recent"]
    return per_player[keep + explain]


def fit(history: pd.DataFrame, before_gw: int, scoring: Scoring | None = None, settings: Settings | None = None) -> Model:
    """Fit the model on all history before before_gw."""
    settings = settings or Settings()
    h = history[history["gw"] < before_gw]
    avg, home_factor, attack, defence = fit_teams(h, before_gw, settings)
    players = fit_players(h, before_gw, settings) if not h.empty else pd.DataFrame()
    return Model(avg, home_factor, attack, defence, players, scoring or Scoring())


def _expected_half_goals(mu: np.ndarray) -> np.ndarray:
    """E[floor(G / 2)] for G ~ Poisson(mu): FPL deducts a point per two goals conceded."""
    k = np.arange(30)
    log_pmf = -mu[:, None] + k[None, :] * np.log(np.maximum(mu[:, None], 1e-12)) - np.array(
        [math.lgamma(i + 1) for i in k]
    )
    return (np.exp(log_pmf) * (k // 2)).sum(axis=1)


MATCH_COLUMNS = [
    "player_id", "team_id", "gw", "opponent_id", "home", "position", "p_any", "p60",
    "exp_goals", "exp_assists", "mu", "defcon_rate", "xp",
]


def predict_matches(model: Model, upcoming: pd.DataFrame, availability: pd.DataFrame | None = None) -> pd.DataFrame:
    """Expected points per player per match, with the numbers behind it.

    upcoming has a row per player per match: player_id, team_id, gw, opponent_id, home.
    availability (optional) has player_id, gw, factor between 0 and 1.
    Besides xp and the pts_ parts, each row has the chances and expected counts
    that the captain simulation in lineup.py needs.
    """
    if model.players.empty or upcoming.empty:
        return pd.DataFrame(columns=MATCH_COLUMNS)
    rows = upcoming.merge(model.players.drop(columns="team_id"), left_on="player_id", right_index=True)
    if availability is not None:
        rows = rows.merge(availability, on=["player_id", "gw"], how="left")
        rows["factor"] = rows["factor"].fillna(1.0)
    else:
        rows["factor"] = 1.0

    s, hfac = model.scoring, model.home_factor
    hf = np.where(rows["home"].astype(bool), hfac, 1 / hfac)
    att_t = rows["team_id"].map(model.attack).fillna(1.0)
    def_t = rows["team_id"].map(model.defence).fillna(1.0)
    att_o = rows["opponent_id"].map(model.attack).fillna(1.0)
    def_o = rows["opponent_id"].map(model.defence).fillna(1.0)
    mu = (model.avg_xg * att_o * def_t / hf).to_numpy(dtype=float)  # goals the team concedes
    attack_mult = def_o * hf  # how much easier scoring is than against an average team
    saves_mult = att_o / hf

    mins = rows["factor"] * rows["exp_minutes"]
    p60 = rows["factor"] * rows["p60"]
    p_any = rows["factor"] * rows["p_any"]
    pos = rows["position"]
    share = mins / 90

    rows["p_any"], rows["p60"], rows["mu"] = p_any, p60, mu
    rows["exp_goals"] = rows["xg90"] * share * attack_mult
    rows["exp_assists"] = rows["xa90"] * share * attack_mult
    rows["pts_minutes"] = p_any * s.short_play + p60 * (s.long_play - s.short_play)
    rows["pts_goals"] = rows["exp_goals"] * pos.map(s.goals)
    rows["pts_assists"] = rows["exp_assists"] * s.assists
    rows["pts_clean_sheet"] = p60 * np.exp(-mu) * pos.map(s.clean_sheets)
    rows["pts_conceded"] = p60 * _expected_half_goals(mu) * pos.map(s.goals_conceded)
    rows["pts_saves"] = rows["saves90"] * share * saves_mult / SAVES_PER_POINT * s.saves
    rows["pts_defcon"] = p60 * rows["defcon_rate"] * pos.map(s.defcon)
    rows["pts_bonus"] = rows["bonus90"] * share
    rows["pts_cards"] = rows["yellow90"] * share * s.yellow
    parts = [c for c in rows.columns if c.startswith("pts_")]
    rows["xp"] = rows[parts].sum(axis=1)
    return rows[[*MATCH_COLUMNS, *parts]].reset_index(drop=True)


def predict(model: Model, upcoming: pd.DataFrame, availability: pd.DataFrame | None = None) -> pd.DataFrame:
    """Expected points per player per gameweek: the matches of a double gameweek added up."""
    matches = predict_matches(model, upcoming, availability)
    if matches.empty:
        return pd.DataFrame(columns=["player_id", "gw", "xp"])
    parts = [c for c in matches.columns if c.startswith("pts_")]
    return matches.groupby(["player_id", "gw"])[["xp", *parts]].sum().reset_index()


def upcoming_matches(bootstrap: dict, fixtures: list[dict], events: list[int]) -> pd.DataFrame:
    """A row per player per match in the given gameweeks."""
    wanted = set(events)
    team_rows = []
    for fx in fixtures:
        if fx["event"] in wanted:
            team_rows.append({"team_id": fx["team_h"], "gw": fx["event"], "opponent_id": fx["team_a"], "home": True})
            team_rows.append({"team_id": fx["team_a"], "gw": fx["event"], "opponent_id": fx["team_h"], "home": False})
    matches = pd.DataFrame(team_rows, columns=["team_id", "gw", "opponent_id", "home"])
    players = pd.DataFrame([{"player_id": p["id"], "team_id": p["team"]} for p in bootstrap["elements"]])
    return players.merge(matches, on="team_id")


_RETURN = re.compile(r"(?:Expected back|until)\s+(\d{1,2})\s+([A-Z][a-z]{2})")
_MONTHS = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], start=1)}


def return_date(news: str, news_added: str | None) -> datetime | None:
    """Parse "Expected back 13 Dec" or "Suspended until 13 Dec" from FPL news."""
    match = _RETURN.search(news or "")
    if not match or match.group(2) not in _MONTHS:
        return None
    added = datetime.fromisoformat(news_added.replace("Z", "+00:00")) if news_added else datetime.now(timezone.utc)
    day, month = int(match.group(1)), _MONTHS[match.group(2)]
    year = added.year + (1 if month < added.month else 0)
    try:
        return datetime(year, month, day, tzinfo=timezone.utc)
    except ValueError:
        return None


def availability(bootstrap: dict, events: list[int]) -> pd.DataFrame:
    """Chance per player per gameweek that he is available, from status, chance and news.

    - With a return date in the news: 0 before that date, 1 from then on.
    - Doubtful (status d): the chance for the next gameweek, then back to 1 within two gameweeks.
    - Injured, suspended or away without a date: the same chance for every gameweek.
    """
    deadlines = {
        e["id"]: datetime.fromisoformat(e["deadline_time"].replace("Z", "+00:00"))
        for e in bootstrap["events"] if e["id"] in set(events)
    }
    rows = []
    for p in bootstrap["elements"]:
        chance, status = p["chance_of_playing_next_round"], p["status"]
        if status == "a" or chance == 100:
            continue
        base = chance / 100 if chance is not None else (0.0 if status in "isun" else 1.0)
        back = return_date(p["news"], p.get("news_added"))
        for i, gw in enumerate(sorted(deadlines)):
            if back is not None:
                factor = 1.0 if deadlines[gw] >= back else 0.0
            elif status == "d":
                factor = min(1.0, base + (1 - base) * i / 2)
            else:
                factor = base
            rows.append({"player_id": p["id"], "gw": gw, "factor": factor})
    return pd.DataFrame(rows, columns=["player_id", "gw", "factor"])


def season_model(bootstrap: dict, fixtures: list[dict], lives: dict[int, dict], first_event: int) -> tuple[pd.DataFrame, Model]:
    """The history of this season so far and the model fitted on it, for predictions from first_event."""
    history = from_live(bootstrap, fixtures, lives)
    return history, fit(history, before_gw=first_event, scoring=Scoring.from_bootstrap(bootstrap))


def season_predictions(bootstrap: dict, fixtures: list[dict], lives: dict[int, dict], events: list[int]) -> pd.DataFrame:
    """Fit the model on this season so far and predict every match in the given gameweeks."""
    if not events:
        return pd.DataFrame(columns=MATCH_COLUMNS)
    _, model = season_model(bootstrap, fixtures, lives, events[0])
    return predict_matches(model, upcoming_matches(bootstrap, fixtures, events), availability(bootstrap, events))


def wide_xp(matches: pd.DataFrame, events: list[int]) -> pd.DataFrame:
    """xP per player: a column xp_<gw> per gameweek, xp_next and xp_total."""
    columns = ["player_id", "xp_next", "xp_total", *[f"xp_{gw}" for gw in events]]
    if not events or matches.empty:
        return pd.DataFrame(columns=columns)
    wide = matches.pivot_table(index="player_id", columns="gw", values="xp", aggfunc="sum")
    wide = wide.reindex(columns=events).fillna(0.0)  # blank gameweek: 0 points
    wide.columns = [f"xp_{gw}" for gw in events]
    wide["xp_next"] = wide[f"xp_{events[0]}"]
    wide["xp_total"] = wide[[f"xp_{gw}" for gw in events]].sum(axis=1)
    return wide.reset_index()[columns]


def expected_points(bootstrap: dict, fixtures: list[dict], lives: dict[int, dict], events: list[int]) -> pd.DataFrame:
    """xP per player for the given gameweeks, see wide_xp."""
    return wide_xp(season_predictions(bootstrap, fixtures, lives, events), events)
