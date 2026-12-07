import streamlit as st

from fpl import team as t
from fpl import ui
from fpl.fixtures import next_event_id

boot, fix = ui.general()
bootstrap = boot.data
players = ui.players_for(boot, fix)

st.title("Mijn team")

upcoming = next_event_id(bootstrap)
team = ui.require_team(bootstrap, players)
entry, history, squad, bank = team.entry, team.history, team.squad, team.bank
current, free_transfers = team.current, team.free_transfers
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

if team.freehit_played:
    st.info(f"Je speelde Free Hit in GW{current}. Hieronder staat je team zoals het terugkomt voor GW{upcoming}.")
st.caption(
    f"Dit is je team bij de deadline van GW{current}. "
    "Transfers die je daarna deed, ziet de tool pas na de volgende deadline."
)

squad_columns = [
    "role", "name", "position", "team", "xp_next", "xp_total", "price", "purchase_price", "sell_price",
    "total_points", "form", "xgi90", "next_fixtures", "yellow_cards", "ban_risk", "status", "news",
]
warnings = ui.card_warnings(squad)
if warnings:
    st.warning("  \n".join(warnings))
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
