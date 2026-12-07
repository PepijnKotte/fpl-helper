import unicodedata

import streamlit as st

from fpl import ui
from fpl.fixtures import next_event_id
from fpl.player_view import player_table


def _plain(text: str) -> str:
    """Lowercase without accents, so "odegaard" finds "Ødegaard"."""
    text = text.replace("ø", "o").replace("Ø", "O")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


boot, fix = ui.general()
players = ui.players_for(boot, fix)

st.title("Spelers")

c1, c2, c3, c4 = st.columns(4)
positions = c1.multiselect("Positie", ["GKP", "DEF", "MID", "FWD"], placeholder="Alle posities")
teams = c2.multiselect("Team", sorted(players["team"].unique()), placeholder="Alle teams")
price_min, price_max = float(players["price"].min()), float(players["price"].max())
max_price = c3.slider("Maximale prijs", price_min, price_max, price_max, step=0.1, format="£%.1fm")
min_minutes = c4.slider("Minimaal gespeelde minuten", 0, int(players["minutes"].max()), 0, step=90)

c5, c6 = st.columns([3, 1], vertical_alignment="bottom")
search = c5.text_input("Zoek op naam", placeholder="Bijvoorbeeld Salah")
only_available = c6.toggle("Alleen beschikbaar", value=True)

view = players[(players["price"] <= max_price) & (players["minutes"] >= min_minutes)]
if positions:
    view = view[view["position"].isin(positions)]
if teams:
    view = view[view["team"].isin(teams)]
if only_available:
    view = view[view["status"] == "Beschikbaar"]
if search:
    needle = _plain(search)
    view = view[view["full_name"].map(_plain).str.contains(needle) | view["name"].map(_plain).str.contains(needle)]

st.caption(
    f"{len(view)} spelers, gesorteerd op verwachte punten (xP) in de komende vijf gameweeks. "
    "Klik op een kolomkop om anders te sorteren. Klik op Uitleg om te zien hoe zijn xP tot stand komt."
)
player_table(
    view,
    key="spelers_uitleg",
    column_order=[
        "name", "team", "position", "price", "xp_next", "xp_total", "total_points", "form", "ep_next", "minutes",
        "xg", "xa", "xgi", "xgi90", "defcon90", "points_per_m", "selected",
        "next_fixtures", "fdr_avg", "n_fixtures", "yellow_cards", "ban_risk", "set_pieces", "status", "news",
    ],
    column_config=ui.player_columns(next_gw=next_event_id(boot.data)),
    height=600,
)
