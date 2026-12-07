"""Shared Streamlit code: loading data through the cache and the sidebar."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from fpl import api
from fpl.config import DATA_DIR
from fpl.api import FplNotFound, FplUnavailable
from fpl.config import load_config
from fpl.fixtures import current_event_id, next_event_id, upcoming_events
from fpl import saves as sv
from fpl import transfers as tr
from fpl.cards import suspension_risk
from fpl.chips import chip_values
from fpl.model import Model, Scoring, availability, predict_matches, season_model, upcoming_matches, wide_xp
from fpl.players import players_frame
from fpl.store import Cached, Store
from fpl.league import Manager, captain_options, normalised_picks, ownership, recommend_captain
from fpl.lineup import Lineup, apply_transfers, best_lineup, simulate_samples
from fpl.team import MyTeam, build_my_team

TZ = ZoneInfo("Europe/Amsterdam")
HOUR = 60 * 60
GENERAL_MAX_AGE = 6 * HOUR  # prices and injury news change during the day
TEAM_MAX_AGE = 1 * HOUR

FDR_COLORS = {
    1: ("#257d5a", "#ffffff"),
    2: ("#00ff86", "#000000"),
    3: ("#e7e7e7", "#000000"),
    4: ("#ff1751", "#ffffff"),
    5: ("#80072d", "#ffffff"),
}


@st.cache_resource
def store() -> Store:
    return Store(DATA_DIR / "fpl.sqlite")


def _warn_if_stale(cached: Cached) -> None:
    if cached.stale:
        st.warning(
            f"FPL is nu niet bereikbaar ({cached.error}). "
            f"Je ziet de data van {format_time(cached.fetched_at)}."
        )


def start_run() -> None:
    """Called once per run from streamlit_app.py: turn a click on "Data verversen" into a forced fetch."""
    st.session_state["force_this_run"] = st.session_state.pop("force_refresh", False)


def force() -> bool:
    return st.session_state.get("force_this_run", False)


def load_general() -> tuple[Cached, Cached]:
    boot = store().fetch("bootstrap", api.bootstrap, GENERAL_MAX_AGE, force())
    fix = store().fetch("fixtures", api.fixtures, GENERAL_MAX_AGE, force())
    _warn_if_stale(boot)
    st.session_state["general"] = (boot, fix)
    st.session_state["lives"] = load_lives(boot.data)
    return boot, fix


def load_lives(bootstrap: dict) -> tuple[dict[int, dict], tuple]:
    """Live data of every finished gameweek, as input for the points model.

    Once FPL has checked a gameweek (data_checked) it does not change any more,
    so it is fetched once and kept.
    """
    lives, version = {}, []
    finished = [e for e in bootstrap["events"] if e["finished"]]
    with st.spinner("Gameweekdata ophalen voor het puntenmodel..."):
        for event in finished:
            gw, checked = event["id"], event["data_checked"]
            max_age = float("inf") if checked else HOUR
            try:
                cached = store().fetch(f"live:{gw}", lambda gw=gw: api.event_live(gw), max_age, force() and not checked)
            except FplUnavailable:
                st.warning(f"De data van GW{gw} is nu niet op te halen. Het puntenmodel rekent zonder deze gameweek.")
                continue
            lives[gw] = cached.data
            version.append((gw, cached.fetched_at))
    return lives, tuple(version)


def general() -> tuple[Cached, Cached]:
    """The bootstrap and fixtures loaded by streamlit_app.py in this run."""
    return st.session_state["general"]


def load_team(key: str, fetcher) -> dict | list:
    cached = store().fetch(key, fetcher, TEAM_MAX_AGE, force())
    _warn_if_stale(cached)
    return cached.data


@st.cache_data(show_spinner="Puntenmodel bijwerken...")
def season_fit(_bootstrap: dict, _fixtures: list, _lives: dict, version: tuple, first_event: int) -> tuple[pd.DataFrame, Model]:
    """This season's history and the model fitted on it. Cached per version (the fetch times)."""
    return season_model(_bootstrap, _fixtures, _lives, first_event)


@st.cache_data(show_spinner="Verwachte punten berekenen...")
def matches(_bootstrap: dict, _fixtures: list, _lives: dict, version: tuple, horizon: int = 5) -> pd.DataFrame:
    """The model's prediction per player per match. Cached per version (the fetch times)."""
    events = upcoming_events(_bootstrap, horizon)
    if not events:
        return predict_matches(Model(0, 1, {}, {}, pd.DataFrame(), Scoring()), pd.DataFrame())
    _, model = season_fit(_bootstrap, _fixtures, _lives, version, events[0])
    upcoming = upcoming_matches(_bootstrap, _fixtures, events)
    return predict_matches(model, upcoming, availability(_bootstrap, events))


@st.cache_data(show_spinner=False)
def players(_bootstrap: dict, _fixtures: list, _lives: dict, version: tuple, horizon: int = 5) -> pd.DataFrame:
    """Players with stats, fixtures, xP and suspension risk. Cached per version, so it is only rebuilt after new data."""
    frame = players_frame(_bootstrap, _fixtures, horizon)
    predicted = matches(_bootstrap, _fixtures, _lives, version, horizon)
    xp = wide_xp(predicted, upcoming_events(_bootstrap, horizon))
    frame = frame.merge(xp, left_on="id", right_on="player_id", how="left").drop(columns="player_id")
    xp_columns = [c for c in xp.columns if c.startswith("xp_")]
    frame[xp_columns] = frame[xp_columns].fillna(0.0)
    risk = suspension_risk(_bootstrap, _fixtures, predicted, Scoring.from_bootstrap(_bootstrap).yellow)
    frame = frame.merge(risk, left_on="id", right_on="player_id", how="left").drop(columns="player_id")
    return frame.sort_values("xp_total", ascending=False).reset_index(drop=True)


def format_time(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, TZ).strftime("%d-%m %H:%M")


def format_deadline(bootstrap: dict, event_id: int) -> str:
    event = next(e for e in bootstrap["events"] if e["id"] == event_id)
    deadline = datetime.fromisoformat(event["deadline_time"].replace("Z", "+00:00")).astimezone(TZ)
    # strftime("%a") follows the system locale, so the Dutch day names are set here.
    day = ["ma", "di", "wo", "do", "vr", "za", "zo"][deadline.weekday()]
    return f"{day} {deadline:%d-%m %H:%M}"


def sidebar(boot: Cached) -> None:
    bootstrap = boot.data
    with st.sidebar:
        current, upcoming = current_event_id(bootstrap), next_event_id(bootstrap)
        if current:
            st.caption(f"Huidige gameweek: GW{current}")
        if upcoming:
            st.caption(f"Deadline GW{upcoming}: {format_deadline(bootstrap, upcoming)}")
        st.caption(f"Data van {format_time(boot.fetched_at)}")
        if "team_id" not in st.session_state:
            st.session_state["team_id"] = load_config().team_id
        st.number_input(
            "Team-ID", min_value=0, step=1, key="team_id",
            help="Staat in de URL als je op de FPL-site naar Points gaat. Zet hem in config.toml om hem te onthouden.",
        )
        if "league_id" not in st.session_state:
            st.session_state["league_id"] = load_config().league_id
        st.number_input(
            "League-ID", min_value=0, step=1, key="league_id",
            help="Staat in de URL van je mini-league onder Leagues. Zet hem in config.toml om hem te onthouden.",
        )
        if st.button("Data verversen", icon=":material/refresh:", width="stretch"):
            st.session_state["force_refresh"] = True
            st.cache_data.clear()
            st.rerun()


def fdr_style(difficulty: pd.DataFrame):
    """Return a function for Styler.apply that colours cells by their FDR."""

    def colour(column: pd.Series) -> list[str]:
        styles = []
        for value in difficulty[column.name]:
            if pd.isna(value):
                styles.append("")
                continue
            background, text = FDR_COLORS[min(5, max(1, round(value)))]
            styles.append(f"background-color: {background}; color: {text}")
        return styles

    return colour


def data_version(boot: Cached, fix: Cached) -> tuple:
    return (boot.fetched_at, fix.fetched_at, st.session_state["lives"][1])


def players_for(boot: Cached, fix: Cached, horizon: int = 5) -> pd.DataFrame:
    return players(boot.data, fix.data, st.session_state["lives"][0], data_version(boot, fix), horizon)


def matches_for(boot: Cached, fix: Cached, horizon: int = 5) -> pd.DataFrame:
    return matches(boot.data, fix.data, st.session_state["lives"][0], data_version(boot, fix), horizon)


@st.cache_data(show_spinner="Beste transfers berekenen...")
def _advice(_players: pd.DataFrame, _squad: pd.DataFrame, key: tuple) -> tuple[list, list]:
    _, _, bank, ft, gws, exclude, keep = key
    options = tr.advise(_players, _squad, bank, ft, list(gws), set(exclude), set(keep))
    alternatives = tr.alternatives(_players, _squad, bank, list(gws), 1, 5, set(exclude), set(keep))
    return options, alternatives


def transfer_advice(boot: Cached, fix: Cached, players: pd.DataFrame, team: MyTeam, free_transfers: int,
                    gws: list[int], exclude=(), keep=()) -> tuple[list[tr.Option], list[tr.Option]]:
    """Options and alternatives, cached per data version, squad, bank and settings."""
    squad = team.squad
    key = (
        data_version(boot, fix), tuple(zip(squad["id"], squad["sell_cost"])), team.bank,
        free_transfers, tuple(gws), tuple(sorted(exclude)), tuple(sorted(keep)),
    )
    return _advice(players, squad, key)


def player_columns(horizon: int = 5, next_gw: int | None = None) -> dict:
    """Dutch labels and formats for the player columns, shared by all pages."""
    cc = st.column_config
    per_gw = {
        f"xp_{gw}": cc.NumberColumn(f"GW{gw}", format="%.1f")
        for gw in range(next_gw, next_gw + horizon)
    } if next_gw else {}
    return {
        "xp_next": cc.NumberColumn(
            f"xP GW{next_gw}" if next_gw else "xP", format="%.1f",
            help="Verwachte punten volgende gameweek volgens ons puntenmodel",
        ),
        "xp_total": cc.NumberColumn(
            f"xP {horizon} GW", format="%.1f",
            help=f"Verwachte punten in de komende {horizon} gameweeks volgens ons puntenmodel",
        ),
        **per_gw,
        "role": cc.TextColumn("", width="small"),
        "name": cc.TextColumn("Speler", pinned=True),
        "team": cc.TextColumn("Team", width="small"),
        "position": cc.TextColumn("Pos", width="small"),
        "price": cc.NumberColumn("Prijs", format="£%.1fm"),
        "purchase_price": cc.NumberColumn("Gekocht", format="£%.1fm"),
        "sell_price": cc.NumberColumn("Verkoop", format="£%.1fm", help="Wat je krijgt als je hem nu verkoopt"),
        "total_points": cc.NumberColumn("Punten"),
        "form": cc.NumberColumn("Vorm", format="%.1f", help="Gemiddelde punten per wedstrijd in de laatste 30 dagen"),
        "ep_next": cc.NumberColumn("xP FPL", format="%.1f", help="Verwachte punten volgende gameweek volgens FPL zelf"),
        "minutes": cc.NumberColumn("Min"),
        "xg": cc.NumberColumn("xG", format="%.2f"),
        "xa": cc.NumberColumn("xA", format="%.2f"),
        "xgi": cc.NumberColumn("xGI", format="%.2f"),
        "xgi90": cc.NumberColumn("xGI/90", format="%.2f", help="Verwachte goals plus assists per 90 minuten"),
        "defcon90": cc.NumberColumn("DefCon/90", format="%.1f", help="Defensieve acties per 90 minuten"),
        "points_per_m": cc.NumberColumn("Pnt/£m", format="%.1f", help="Punten per miljoen"),
        "selected": cc.NumberColumn("Eigendom %", format="%.1f"),
        "next_fixtures": cc.TextColumn(f"Komende {horizon}", width="large"),
        "fdr_avg": cc.NumberColumn(f"FDR {horizon}", format="%.2f", help="Gemiddelde moeilijkheid, 1 is makkelijk en 5 is moeilijk"),
        "n_fixtures": cc.NumberColumn("Wedstr.", help=f"Aantal wedstrijden in de komende {horizon} gameweeks"),
        "yellow_cards": cc.NumberColumn("Geel", help="Gele kaarten in de competitie dit seizoen"),
        "ban_risk": cc.NumberColumn(
            "Schorsing", format="percent",
            help="Kans dat hij de gele kaarten haalt voor een schorsing van een wedstrijd: vijf in de eerste 19 "
            "wedstrijden van zijn club. Leeg als hij er nog meer dan twee nodig heeft. De xP rekent hier niet mee.",
        ),
        "set_pieces": cc.TextColumn("Spelhervattingen", help="Welke spelhervattingen hij neemt volgens FPL. 1e is de eerste nemer."),
        "status": cc.TextColumn("Status"),
        "news": cc.TextColumn("Nieuws", width="large"),
    }


def card_warnings(players: pd.DataFrame) -> list[str]:
    """A line per player who is one yellow card away from a ban."""
    one_away = players[players["cards_needed"] == 1].sort_values("ban_risk", ascending=False)
    return [
        f"**{p['name']}** staat op {p['yellow_cards']} gele kaarten. Nog een gele kaart tot en met "
        f"GW{int(p['ban_deadline_gw'])} en hij mist de wedstrijd daarna ({p['ban_risk']:.0%} kans)."
        for _, p in one_away.iterrows()
    ]


def require_team(bootstrap: dict, players: pd.DataFrame) -> MyTeam:
    """Load the team from the team-ID in the sidebar, or stop the page with an explanation."""
    team_id = st.session_state.get("team_id") or 0
    if not team_id:
        st.info(
            "Vul je team-ID in de zijbalk in. Je vindt het in de URL als je op de FPL-site naar Points gaat: "
            "fantasy.premierleague.com/entry/**team-ID**/event/... "
            "Zet het in config.toml, dan hoef je het niet steeds in te vullen."
        )
        st.stop()
    current = current_event_id(bootstrap)
    if current is None:
        st.info("Het seizoen is nog niet begonnen. Je team is zichtbaar na de deadline van GW1.")
        st.stop()
    try:
        entry = load_team(f"entry:{team_id}", lambda: api.entry(team_id))
        history = load_team(f"history:{team_id}", lambda: api.entry_history(team_id))
        transfers = load_team(f"transfers:{team_id}", lambda: api.entry_transfers(team_id))
        picks = load_team(f"picks:{team_id}:{current}", lambda: api.entry_picks(team_id, current))
        base = picks
        # After a Free Hit the squad goes back to the squad of the gameweek before.
        if picks.get("active_chip") == "freehit" and current > 1:
            base = load_team(f"picks:{team_id}:{current - 1}", lambda: api.entry_picks(team_id, current - 1))
    except FplNotFound:
        st.error(f"Er is geen team gevonden met ID {team_id}.")
        st.stop()
    except FplUnavailable as exc:
        st.error(f"FPL is niet bereikbaar en er is nog geen opgeslagen data van dit team. ({exc})")
        st.stop()
    return build_my_team(entry, history, transfers, picks, base, players, current)


def planned_lineup(boot: Cached, fix: Cached, players: pd.DataFrame, team: MyTeam, gws: list[int],
                   with_transfers: bool) -> tuple[list[int], Lineup, "tr.Option | None"]:
    """Your squad for the next gameweek (with or without the advised transfers) and its best lineup."""
    options, _ = transfer_advice(boot, fix, players, team, team.free_transfers, gws)
    best = options[0] if options else None
    squad_ids = team.squad["id"].tolist()
    if with_transfers and best:
        squad_ids = apply_transfers(squad_ids, best.out_ids, best.in_ids)
    return squad_ids, best_lineup(players[players["id"].isin(squad_ids)]), best


def load_league(bootstrap: dict) -> tuple[str, list[Manager]] | None:
    """The name and managers of the mini-league from the league-ID in the sidebar, or None without an ID."""
    league_id = st.session_state.get("league_id") or 0
    current = current_event_id(bootstrap)
    if not league_id or current is None:
        return None
    try:
        standings = load_team(f"league:{league_id}", lambda: api.league_standings(league_id))
    except FplNotFound:
        st.error(f"Er is geen mini-league gevonden met ID {league_id}.")
        return None
    except FplUnavailable as exc:
        st.error(f"FPL is niet bereikbaar en er is nog geen opgeslagen data van deze league. ({exc})")
        return None
    if standings["standings"]["has_next"]:
        st.caption("Deze league heeft meer dan 50 teams. De tool gebruikt alleen de eerste 50.")

    managers = []
    for row in standings["standings"]["results"]:
        entry = row["entry"]
        try:
            picks = load_team(f"picks:{entry}:{current}", lambda: api.entry_picks(entry, current))
            if picks.get("active_chip") == "freehit" and current > 1:
                picks = load_team(f"picks:{entry}:{current - 1}", lambda: api.entry_picks(entry, current - 1))
            history = load_team(f"history:{entry}", lambda: api.entry_history(entry))
        except (FplNotFound, FplUnavailable):
            continue  # a team that joined after the deadline has no picks yet
        managers.append(
            Manager(
                entry=entry,
                team_name=row["entry_name"],
                manager=row["player_name"],
                rank=row["rank"],
                last_rank=row["last_rank"],
                total=row["total"],
                event_total=row["event_total"],
                picks=normalised_picks(picks["picks"]),
                chips=tuple(history["chips"]),
            )
        )
    return standings["league"]["name"], managers


LEAGUE_SIMULATIONS = 10_000


def league_captain(boot: Cached, fix: Cached, managers: list[Manager], me: int, players: pd.DataFrame,
                   squad_ids: list[int], lineup: Lineup, gw: int, horizon: int = 5) -> tuple[int, pd.DataFrame, pd.DataFrame]:
    """The captain advice for the mini-league: the pick, the options per candidate and the ownership of rivals."""
    owned = ownership(managers, me).set_index("player_id")
    relevant = set(squad_ids) | set(owned.index)
    upcoming = matches_for(boot, fix, horizon)
    upcoming = upcoming[(upcoming["gw"] == gw) & upcoming["player_id"].isin(relevant)]
    samples = simulate_samples(upcoming, Scoring.from_bootstrap(boot.data), LEAGUE_SIMULATIONS)
    xp = players.set_index("id")["xp_next"]
    candidates = sorted(lineup.starters, key=lambda p: -xp[p])[:5]
    options = captain_options(samples, managers, me, lineup.starters, candidates, LEAGUE_SIMULATIONS).set_index("player_id")
    return recommend_captain(options, candidates), options, owned


@st.cache_data(show_spinner="Chips doorrekenen voor de rest van het seizoen...")
def _chip_values(_players: pd.DataFrame, _squad: pd.DataFrame, key: tuple) -> pd.DataFrame:
    _, _, bank, gws = key
    return chip_values(_players, _squad, bank, list(gws))


def chip_values_for(boot: Cached, fix: Cached, players: pd.DataFrame, team: MyTeam, gws: list[int]) -> pd.DataFrame:
    squad = team.squad
    key = (data_version(boot, fix), tuple(zip(squad["id"], squad["sell_cost"])), team.bank, tuple(gws))
    return _chip_values(players, squad, key)


@st.cache_data(show_spinner="Beste selectie berekenen...")
def _best_squad(_players: pd.DataFrame, _squad: pd.DataFrame, key: tuple) -> "tr.Option | None":
    _, _, bank, gws = key
    return tr.solve(_players, _squad, bank, list(gws), None)


def best_squad_for(boot: Cached, fix: Cached, players: pd.DataFrame, team: MyTeam, gws: list[int]) -> "tr.Option | None":
    """The best fifteen for these gameweeks with free transfers, as with a Wildcard or Free Hit."""
    squad = team.squad
    key = (data_version(boot, fix), tuple(zip(squad["id"], squad["sell_cost"])), team.bank, tuple(gws))
    return _best_squad(players, squad, key)


@st.cache_data(show_spinner="Beste manier zoeken om hem te halen...")
def _bring_in(_players: pd.DataFrame, _squad: pd.DataFrame, key: tuple) -> list:
    _, _, bank, ft, gws, target, max_hits, keep = key
    return tr.bring_in(_players, _squad, bank, ft, list(gws), target, max_hits, set(keep))


def bring_in_for(boot: Cached, fix: Cached, players: pd.DataFrame, team: MyTeam, free_transfers: int,
                 gws: list[int], target: int, max_hits: int, keep=()) -> list[tr.Option]:
    """The ways to get target into the squad, cached per data version, squad, bank and settings."""
    squad = team.squad
    key = (
        data_version(boot, fix), tuple(zip(squad["id"], squad["sell_cost"])), team.bank,
        free_transfers, tuple(gws), target, max_hits, tuple(sorted(keep)),
    )
    return _bring_in(players, squad, key)


def save_store() -> "sv.LocalStore | sv.GistStore":
    """Where saved teams live: a private Gist if a GitHub token is set in the secrets, else a local file."""
    try:
        token = st.secrets.get("github_token")
        gist_id = st.secrets.get("saves_gist_id")
    except FileNotFoundError:  # no secrets.toml
        token = gist_id = None
    if token:
        return sv.GistStore(token, gist_id)
    return sv.LocalStore(DATA_DIR / "saved_teams.json")


def saved_teams(reload: bool = False) -> list["sv.SavedTeam"]:
    """The saved teams, read once per session and again after a change."""
    if reload or "saved_teams" not in st.session_state:
        store = st.session_state.setdefault("save_store", save_store())
        st.session_state["saved_teams"] = store.load()
    return st.session_state["saved_teams"]


def write_saved_teams(teams: list["sv.SavedTeam"]) -> None:
    store = st.session_state.setdefault("save_store", save_store())
    store.save_all(teams)
    st.session_state["saved_teams"] = list(teams)
