"""Shared Streamlit code: loading data through the cache and the sidebar."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from fpl import api
from fpl.config import DATA_DIR
from fpl.fixtures import current_event_id, next_event_id
from fpl.players import players_frame
from fpl.store import Cached, Store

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
    return boot, fix


def general() -> tuple[Cached, Cached]:
    """The bootstrap and fixtures loaded by streamlit_app.py in this run."""
    return st.session_state["general"]


def load_team(key: str, fetcher) -> dict | list:
    cached = store().fetch(key, fetcher, TEAM_MAX_AGE, force())
    _warn_if_stale(cached)
    return cached.data


@st.cache_data(show_spinner=False)
def players(_bootstrap: dict, _fixtures: list, version: float, horizon: int = 5) -> pd.DataFrame:
    """Cached per version (the fetch time), so the frame is only rebuilt after new data."""
    return players_frame(_bootstrap, _fixtures, horizon)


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


def players_for(boot: Cached, fix: Cached, horizon: int = 5) -> pd.DataFrame:
    return players(boot.data, fix.data, (boot.fetched_at, fix.fetched_at), horizon)


def player_columns(horizon: int = 5) -> dict:
    """Dutch labels and formats for the player columns, shared by all pages."""
    cc = st.column_config
    return {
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
        "status": cc.TextColumn("Status"),
        "news": cc.TextColumn("Nieuws", width="large"),
    }
