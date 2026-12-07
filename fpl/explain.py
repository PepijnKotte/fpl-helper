"""The numbers behind the xP of one player, so the app can explain every step of the model.

Nothing here changes a prediction: it takes the fitted model and the predicted
matches and lays out how each part came about.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from fpl.model import DEFCON_THRESHOLD, Model, Settings

PARTS = {
    "pts_minutes": "Minuten",
    "pts_goals": "Goals",
    "pts_assists": "Assists",
    "pts_clean_sheet": "De nul",
    "pts_conceded": "Tegengoals",
    "pts_saves": "Reddingen",
    "pts_defcon": "Def. acties",
    "pts_bonus": "Bonus",
    "pts_cards": "Kaarten",
}


@dataclass(frozen=True)
class Rate:
    """A rate per 90 minutes: his own number, the prior it is pulled towards, and the result."""

    own: float  # his own rate per 90, from his weighted matches
    prior: float  # what the model assumes without data about him
    prior_minutes: float
    own_share: float  # how much his own rate counts in the result
    result: float


@dataclass(frozen=True)
class Explanation:
    player_id: int
    position: str
    matches: pd.DataFrame  # a row per upcoming match with the parts of the xP and the numbers behind them
    recent: pd.DataFrame  # his last matches, as input for the expected minutes
    rates: dict[str, Rate]
    defcon: dict  # hits, matches, prior and rate of the defensive contribution
    minutes: dict  # expected minutes before and after the correction
    availability: pd.DataFrame  # gw and factor, only when news lowers his chance to play
    weights: pd.DataFrame  # how much a match counts by its age
    weighted_minutes: float  # his minutes this season, recent matches counting more
    avg_xg: float
    home_factor: float


def _rate(row: pd.Series, name: str, prior_minutes: float) -> Rate:
    minutes = float(row["w_minutes"])
    own = float(row[f"w_{name}"]) / minutes * 90 if minutes > 0 else 0.0
    return Rate(
        own=own,
        prior=float(row[f"prior_{name}90"]),
        prior_minutes=prior_minutes,
        own_share=minutes / (minutes + prior_minutes),
        result=float(row[f"{name}90"]),
    )


def recent_matches(history: pd.DataFrame, player_id: int, settings: Settings, short: dict[int, str]) -> pd.DataFrame:
    """His last matches with the weight each one gets in the expected minutes."""
    own = history[history["player_id"] == player_id].sort_values("gw").tail(settings.recent_matches).copy()
    if own.empty:
        return pd.DataFrame(columns=["GW", "Tegenstander", "Minuten", "Gewicht"])
    own["age"] = own["gw"].rank(ascending=False) - 1
    own["weight"] = 0.5 ** (own["age"] / settings.minutes_half_life)
    opponent = own["opponent_id"].map(lambda t: short.get(t, "-") if pd.notna(t) else "dubbel")
    venue = own["home"].map(lambda h: "" if pd.isna(h) else " (H)" if h else " (A)")
    return pd.DataFrame({
        "GW": own["gw"].to_numpy(),
        "Tegenstander": (opponent + venue).to_numpy(),
        "Minuten": (own["minutes"] / own["n_fixtures"]).to_numpy(),
        "Gewicht": (own["weight"] / own["weight"].sum()).to_numpy(),
    }).iloc[::-1].reset_index(drop=True)


def match_table(model: Model, player_matches: pd.DataFrame, short: dict[int, str]) -> pd.DataFrame:
    """Per upcoming match: the opponent, the multipliers the model used and the parts of the xP."""
    m = player_matches.sort_values(["gw", "opponent_id"]).copy()
    home = m["home"].astype(bool)
    hf = np.where(home, model.home_factor, 1 / model.home_factor)
    m["opponent"] = m["opponent_id"].map(short) + np.where(home, " (H)", " (A)")
    m["opp_defence"] = m["opponent_id"].map(model.defence).fillna(1.0)
    m["opp_attack"] = m["opponent_id"].map(model.attack).fillna(1.0)
    m["venue_factor"] = hf
    m["attack_mult"] = m["opp_defence"] * hf
    m["p_clean_sheet"] = np.exp(-m["mu"])
    return m.reset_index(drop=True)


def history_weights(half_life: float, ages: int = 16) -> pd.DataFrame:
    """How much a match counts, by how many gameweeks ago it was played."""
    age = np.arange(ages)
    return pd.DataFrame({"Gameweeks geleden": age + 1, "Telt mee voor": 0.5 ** (age / half_life)})


def explain(model: Model, history: pd.DataFrame, predicted: pd.DataFrame, availability: pd.DataFrame,
            bootstrap: dict, player_id: int, settings: Settings | None = None) -> Explanation | None:
    """Everything behind the xP of a player. None if the model has no data about him."""
    settings = settings or Settings()
    if player_id not in model.players.index:
        return None
    row = model.players.loc[player_id]
    short = {t["id"]: t["short_name"] for t in bootstrap["teams"]}
    rates = {
        name: _rate(row, name, settings.bonus_prior_minutes if name == "bonus" else settings.player_prior_minutes)
        for name in ("xg", "xa", "bonus", "saves", "yellow")
    }
    position = row["position"]
    defcon = {
        "threshold": DEFCON_THRESHOLD.get(position),
        "hits": float(row["defcon_hits"]),
        "matches": float(row["defcon_matches"]),
        "prior": float(row["prior_defcon_rate"]),
        "prior_matches": settings.defcon_prior_matches,
        "rate": float(row["defcon_rate"]),
    }
    minutes = {
        "recent": float(row["exp_minutes_recent"]),
        "p60_recent": float(row["p60_recent"]),
        "p_any_recent": float(row["p_any_recent"]),
        "exp_minutes": float(row["exp_minutes"]),
        "p60": float(row["p60"]),
        "p_any": float(row["p_any"]),
        "minutes_factor": settings.minutes_factor,
        "p60_factor": settings.p60_factor,
        "p_any_factor": settings.p_any_factor,
    }
    own_matches = predicted[predicted["player_id"] == player_id]
    return Explanation(
        player_id=player_id,
        position=position,
        matches=match_table(model, own_matches, short),
        recent=recent_matches(history, player_id, settings, short),
        rates=rates,
        defcon=defcon,
        minutes=minutes,
        availability=availability[availability["player_id"] == player_id][["gw", "factor"]].reset_index(drop=True),
        weights=history_weights(settings.half_life),
        weighted_minutes=float(row["w_minutes"]),
        avg_xg=model.avg_xg,
        home_factor=model.home_factor,
    )

