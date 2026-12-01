import streamlit as st

from fpl import api, ui
from fpl import team as t
from fpl.api import FplNotFound, FplUnavailable
from fpl.config import load_config
from fpl.fixtures import current_event_id, next_event_id

boot, fix = ui.general()
bootstrap = boot.data
players = ui.players_for(boot, fix)

st.title("Mijn team")

team_id = st.number_input(
    "Team-ID",
    min_value=0,
    step=1,
    value=st.session_state.get("team_id", load_config().team_id),
    help="Staat in de URL als je op de FPL-site naar Points gaat. Vul hem in config.toml in om hem te onthouden.",
)
if not team_id:
    st.info(
        "Vul je team-ID in. Je vindt het in de URL als je op de FPL-site naar Points gaat: "
        "fantasy.premierleague.com/entry/**team-ID**/event/... "
        "Zet het in config.toml, dan hoef je het niet steeds in te vullen."
    )
    st.stop()
st.session_state["team_id"] = team_id

current, upcoming = current_event_id(bootstrap), next_event_id(bootstrap)
if current is None:
    st.info("Het seizoen is nog niet begonnen. Je team is zichtbaar na de deadline van GW1.")
    st.stop()

try:
    entry = ui.load_team(f"entry:{team_id}", lambda: api.entry(team_id))
    history = ui.load_team(f"history:{team_id}", lambda: api.entry_history(team_id))
    transfers = ui.load_team(f"transfers:{team_id}", lambda: api.entry_transfers(team_id))
    picks = ui.load_team(f"picks:{team_id}:{current}", lambda: api.entry_picks(team_id, current))
    base = picks
    # After a Free Hit the squad goes back to the squad of the gameweek before.
    if picks.get("active_chip") == "freehit" and current > 1:
        base = ui.load_team(f"picks:{team_id}:{current - 1}", lambda: api.entry_picks(team_id, current - 1))
except FplNotFound:
    st.error(f"Er is geen team gevonden met ID {team_id}.")
    st.stop()
except FplUnavailable as exc:
    st.error(f"FPL is niet bereikbaar en er is nog geen opgeslagen data van dit team. ({exc})")
    st.stop()

freehit_events = {c["event"] for c in history["chips"] if c["name"] == "freehit"}
squad_ids = [p["element"] for p in base["picks"]]
start_prices = players.set_index("id").eval("now_cost - cost_change_start").to_dict()
purchase = t.purchase_prices(squad_ids, transfers, freehit_events, start_prices)
squad = t.squad_frame(base["picks"], players, purchase)

bank = base["entry_history"]["bank"]
free_transfers = t.free_transfers(history["current"], history["chips"])
sell_value = (squad["sell_cost"].sum() + bank) / 10

st.subheader(entry["name"])
st.caption(f"{entry['player_first_name']} {entry['player_last_name']}")

m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Totaal punten", entry["summary_overall_points"])
m2.metric("Rank", f"{entry['summary_overall_rank']:,}".replace(",", ".") if entry["summary_overall_rank"] else "-")
m3.metric(f"Punten GW{entry['current_event']}", entry["summary_event_points"])
m4.metric("In de bank", f"£{bank / 10:.1f}m", help=f"Verkoopwaarde van je hele team plus bank: £{sell_value:.1f}m")
if upcoming:
    m5.metric(
        f"Vrije transfers GW{upcoming}",
        free_transfers,
        help="Een schatting op basis van je transfers per gameweek. "
        "Extra transfers die FPL een keer uitdeelt, staan niet in de openbare data.",
    )

chips = t.chip_status(bootstrap["chips"], history["chips"], upcoming)
available = [c.label for c in chips if c.available]
st.write("**Chips beschikbaar:** " + (", ".join(available) if available else "geen"))
with st.expander("Alle chips"):
    st.dataframe(
        [{"Chip": c.label, "Periode": c.window, "Status": c.status} for c in chips],
        hide_index=True,
    )

if picks.get("active_chip") == "freehit":
    st.info(f"Je speelde Free Hit in GW{current}. Hieronder staat je team zoals het terugkomt voor GW{upcoming}.")
st.caption(
    f"Dit is je team bij de deadline van GW{current}. "
    "Transfers die je daarna deed, ziet de tool pas na de volgende deadline."
)

squad_columns = [
    "role", "name", "position", "team", "xp_next", "xp_total", "price", "purchase_price", "sell_price",
    "total_points", "form", "xgi90", "next_fixtures", "status", "news",
]
st.markdown("#### Basis")
st.dataframe(
    squad[~squad["bench"]], column_order=squad_columns, column_config=ui.player_columns(next_gw=upcoming),
    hide_index=True, width="stretch",
)
st.markdown("#### Bank")
st.dataframe(
    squad[squad["bench"]], column_order=squad_columns, column_config=ui.player_columns(next_gw=upcoming),
    hide_index=True, width="stretch",
)

st.markdown("#### Vervanger zoeken")
by_id = squad.set_index("id")
out_id = st.selectbox(
    "Welke speler wil je vervangen?",
    squad["id"].tolist(),
    format_func=lambda pid: f"{by_id.loc[pid, 'name']} ({by_id.loc[pid, 'position']}, verkoop £{by_id.loc[pid, 'sell_price']:.1f}m)",
)
out = by_id.loc[out_id]
st.caption(
    f"Budget: £{(bank + out['sell_cost']) / 10:.1f}m "
    f"(verkoopprijs £{out['sell_price']:.1f}m plus £{bank / 10:.1f}m in de bank). "
    f"Spelers van clubs waar je al drie spelers van hebt, vallen af."
)
c1, c2 = st.columns(2)
only_available = c1.toggle("Alleen beschikbaar", value=True, key="replace_available")
min_minutes = c2.slider("Minimaal gespeelde minuten", 0, int(players["minutes"].max()), 270, step=90)

candidates = t.replacement_candidates(players, squad, out_id, bank)
candidates = candidates[candidates["minutes"] >= min_minutes]
if only_available:
    candidates = candidates[candidates["status"] == "Beschikbaar"]
st.dataframe(
    candidates.head(25),
    column_order=[
        "name", "team", "price", "xp_next", "xp_total", "total_points", "form", "minutes", "xgi90",
        "defcon90", "points_per_m", "selected", "next_fixtures", "fdr_avg", "news",
    ],
    column_config=ui.player_columns(next_gw=upcoming),
    hide_index=True,
    width="stretch",
)
