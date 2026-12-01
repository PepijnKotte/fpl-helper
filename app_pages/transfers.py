import pandas as pd
import streamlit as st

from fpl import transfers as tr
from fpl import ui
from fpl.fixtures import upcoming_events

boot, fix = ui.general()
bootstrap = boot.data

st.title("Transfers")

c1, c2 = st.columns(2)
horizon = c1.slider("Aantal gameweeks vooruit", 1, 8, 5)
players = ui.players_for(boot, fix, horizon)
team = ui.require_team(bootstrap, players)
free_transfers = c2.number_input(
    "Vrije transfers",
    min_value=0,
    max_value=tr.MAX_FREE_TRANSFERS,
    value=team.free_transfers,
    help="De tool schat dit aantal. Als FPL een ander aantal laat zien, pas het hier aan.",
)
gws = upcoming_events(bootstrap, horizon)
if not gws:
    st.info("Er zijn geen gameweeks meer dit seizoen.")
    st.stop()

squad = team.squad
names = players.set_index("id")["name"].to_dict()
with st.expander("Spelers vastzetten of uitsluiten"):
    keep = st.multiselect(
        "Niet verkopen", squad["id"].tolist(), format_func=names.get, placeholder="Geen",
    )
    exclude = st.multiselect(
        "Niet kopen", players[~players["id"].isin(squad["id"])]["id"].tolist(),
        format_func=lambda pid: f"{names[pid]} ({players.set_index('id').at[pid, 'team']})",
        placeholder="Geen",
    )


@st.cache_data(show_spinner="Beste transfers berekenen...")
def advice(_players: pd.DataFrame, _squad: pd.DataFrame, key: tuple) -> tuple[list, list]:
    """Cached per key: the data version, the squad, the bank and the settings."""
    _, _, bank, ft, gws, exclude, keep = key
    options = tr.advise(_players, _squad, bank, ft, list(gws), set(exclude), set(keep))
    alternatives = tr.alternatives(_players, _squad, bank, list(gws), 1, 5, set(exclude), set(keep))
    return options, alternatives


key = (
    (boot.fetched_at, fix.fetched_at, st.session_state["lives"][1]),
    tuple(zip(squad["id"], squad["sell_cost"])), team.bank,
    free_transfers, tuple(gws), tuple(sorted(exclude)), tuple(sorted(keep)),
)
options, alternatives = advice(players, squad, key)
if not options:
    st.error("Er is geen geldige selectie gevonden. Misschien sluiten de instellingen te veel spelers uit.")
    st.stop()

by_id = players.set_index("id")
gw_label = f"GW{gws[0]}" if len(gws) == 1 else f"GW{gws[0]}-{gws[-1]}"


def describe(option: tr.Option) -> str:
    pairs = []
    outs = sorted(option.out_ids, key=lambda p: by_id.at[p, "element_type"])
    ins = sorted(option.in_ids, key=lambda p: by_id.at[p, "element_type"])
    for out_id, in_id in zip(outs, ins):
        pairs.append(f"{names[out_id]} → {names[in_id]}")
    return ", ".join(pairs) if pairs else "Geen transfer"


best = options[0]
if best.n_transfers == 0:
    st.success(
        f"**Advies: bewaar je transfer.** Geen enkele transfer levert genoeg op om een vrije transfer "
        f"voor volgende week op te geven. Volgende week heb je dan "
        f"{tr.next_free_transfers(free_transfers, 0)} vrije transfers."
    )
else:
    hit_text = f" met een hit van -{best.hit}" if best.hit else ""
    st.success(
        f"**Advies: {describe(best)}**{hit_text}. "
        f"Dit levert naar verwachting {best.gain:+.1f} punten op in {gw_label}, de hit al afgetrokken. "
        f"Daarna staat er £{best.bank_after / 10:.1f}m in de bank."
    )

st.markdown("#### Alle opties")
st.caption(
    f"Per aantal transfers de beste keuze voor {gw_label}. xP is de verwachte score van je beste elf plus de "
    f"captain, opgeteld over de gameweeks. De score telt ook mee wat je verliest aan vrije transfers voor "
    f"volgende week: een bewaarde transfer is {tr.FT_VALUE} punt waard."
)
rows = [
    {
        "Transfers": o.n_transfers,
        "Wissels": describe(o),
        "xP": o.xp,
        "Hit": -o.hit if o.hit else 0,
        "Winst": o.gain,
        "Score": o.score,
        "Bank na": o.bank_after / 10,
    }
    for o in sorted(options, key=lambda o: o.n_transfers)
]
st.dataframe(
    pd.DataFrame(rows),
    column_config={
        "Wissels": st.column_config.TextColumn(width="large"),
        "xP": st.column_config.NumberColumn(format="%.1f"),
        "Winst": st.column_config.NumberColumn(format="%+.1f", help="xP min de xP zonder transfer, min de hit"),
        "Score": st.column_config.NumberColumn(format="%+.1f", help="Winst plus de waarde van bewaarde vrije transfers"),
        "Bank na": st.column_config.NumberColumn(format="£%.1fm"),
    },
    hide_index=True,
    width="stretch",
)

if best.n_transfers:
    st.markdown("#### Verwachte punten van het advies")
    xp_cols = [f"xp_{gw}" for gw in gws]
    compare = by_id.loc[list(best.out_ids) + list(best.in_ids), ["name", "team", "position", "price", *xp_cols, "xp_total", "next_fixtures"]]
    compare.insert(0, "Richting", ["Uit"] * len(best.out_ids) + ["In"] * len(best.in_ids))
    st.dataframe(
        compare,
        column_config={"Richting": st.column_config.TextColumn("", width="small"),
                       **ui.player_columns(len(gws), gws[0])},
        hide_index=True,
        width="stretch",
    )

st.markdown("#### Andere opties voor een transfer")
st.caption("De vijf beste transfers met verschillende nieuwe spelers, zonder hit en zonder de waarde van bewaren.")
st.dataframe(
    pd.DataFrame(
        [{"Wissel": describe(o), "Winst": o.gain, "Bank na": o.bank_after / 10} for o in alternatives]
    ),
    column_config={
        "Winst": st.column_config.NumberColumn(format="%+.1f"),
        "Bank na": st.column_config.NumberColumn(format="£%.1fm"),
    },
    hide_index=True,
    width="stretch",
)

st.caption(
    "Het advies gaat ervan uit dat je de transfers nu doet en daarna niets meer wisselt in deze gameweeks. "
    f"Transfers die je na de deadline van GW{team.current} al deed, ziet de tool nog niet."
)
