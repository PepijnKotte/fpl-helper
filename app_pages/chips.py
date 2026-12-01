import pandas as pd
import streamlit as st

from fpl import chips as ch
from fpl import ui
from fpl.fixtures import next_event_id, upcoming_events
from fpl.lineup import best_lineup

WILDCARD_HORIZON = 5
CLOSE = 0.5  # gameweeks within this many xP of the best are about as good

boot, fix = ui.general()
bootstrap = boot.data
upcoming = next_event_id(bootstrap)
if upcoming is None:
    st.info("Er zijn geen gameweeks meer dit seizoen.")
    st.stop()

st.title("Chips")
gws = upcoming_events(bootstrap, 38)
players = ui.players_for(boot, fix, len(gws))
team = ui.require_team(bootstrap, players)
names = players.set_index("id")["name"]

slots = ch.open_chips(bootstrap["chips"], team.history["chips"], upcoming)
if not slots:
    st.info("Je hebt geen chips meer over dit seizoen.")
    st.stop()

overview = ch.gameweek_overview(bootstrap, fix.data, gws)
special = overview[(overview["blank"] != "") | (overview["double"] != "")]
values = ui.chip_values_for(boot, fix, players, team, gws).set_index("gw")
proposal = ch.plan(values.reset_index(), slots)

# 1. Schedule
st.subheader("Programma")
if special.empty:
    st.info(
        f"Er zijn nog geen double of blank gameweeks bekend tot en met GW{gws[-1]}. "
        "FPL maakt die vaak pas later in het seizoen bekend, als de bekerwedstrijden vastliggen. "
        "Bench Boost en Free Hit leveren daar het meeste op."
    )
else:
    st.dataframe(
        special.rename(columns={"gw": "GW", "matches": "Wedstrijden", "blank": "Blank", "double": "Double"}),
        hide_index=True, width="stretch",
    )

# 2. Proposal
st.subheader("Voorstel")


def window_has_special(slot: ch.ChipSlot) -> bool:
    return bool(((special["gw"] >= slot.start) & (special["gw"] <= slot.stop)).any())


for slot in slots:
    if slot.name == "wildcard":
        continue
    gw = proposal.get(slot)
    if gw is None:
        continue
    in_window = values.loc[slot.start:slot.stop, slot.name]
    close = in_window[in_window >= in_window.max() - CLOSE].index.tolist()
    detail = f"+{values.at[gw, slot.name]:.1f} xP"
    if slot.name == "3xc":
        detail += f" met {names[values.at[gw, '3xc_player']]}"
    if window_has_special(slot):
        st.success(f"**{slot.label}:** GW{gw}, {detail}.")
    elif slot.stop - upcoming < 8:
        others = [g for g in close if g != gw]
        if len(others) == len(in_window) - 1 and others:
            tail = " De andere gameweeks in deze periode liggen binnen een half punt, dus een andere week kan ook."
        elif others:
            tail = " Bijna even goed: " + ", ".join(f"GW{g}" for g in others) + "."
        else:
            tail = ""
        st.success(f"**{slot.label}:** GW{gw}, {detail}.{tail}")
    else:
        st.write(
            f"**{slot.label}:** wacht. Zonder doubles of blanks liggen de gameweeks dicht bij elkaar "
            f"(nu het hoogst in GW{gw}, {detail})."
        )

# 3. Wildcard
wildcard = next((s for s in slots if s.name == "wildcard"), None)
if wildcard:
    st.subheader("Wildcard")
    wc_gws = [g for g in gws if g >= wildcard.start][:WILDCARD_HORIZON]
    option = ui.best_squad_for(boot, fix, players, team, wc_gws)
    keep_xp = values.loc[wc_gws, "base"].sum()
    if option:
        when = "nu" if wildcard.start == upcoming else f"in GW{wildcard.start}"
        st.write(
            f"Een wildcard {when} levert naar verwachting **{option.xp - keep_xp:+.1f} xP** op over "
            f"GW{wc_gws[0]}-{wc_gws[-1]}, met {len(option.in_ids)} nieuwe spelers. "
            "Dat is ten opzichte van je huidige team zonder andere transfers. Met je gewone transfers "
            "is de winst kleiner. Een wildcard is vooral nuttig als je veel spelers tegelijk wilt vervangen, "
            "of vlak voor een reeks doubles."
        )
        with st.expander("Wildcard-selectie"):
            squad = players[players["id"].isin(set(team.squad["id"]) - set(option.out_ids) | set(option.in_ids))]
            st.dataframe(
                squad.sort_values(["element_type", "xp_total"], ascending=[True, False]),
                column_order=["name", "team", "position", "price", *[f"xp_{g}" for g in wc_gws]],
                column_config={"name": "Speler", "team": "Team", "position": "Pos",
                               "price": st.column_config.NumberColumn("Prijs", format="£%.1fm"),
                               **{f"xp_{g}": st.column_config.NumberColumn(f"GW{g}", format="%.1f") for g in wc_gws}},
                hide_index=True, width="stretch",
            )

# 4. Values per gameweek
st.subheader("Waarde per gameweek")
st.caption(
    "Wat elke chip oplevert met je huidige team. Triple Captain is de xP van je beste captain, Bench Boost "
    "de xP van je bank en Free Hit het verschil tussen het beste team voor die week en je eigen team. "
    "Vetgedrukt is het voorstel."
)
table = pd.DataFrame({
    "GW": values.index,
    "Triple Captain": values["3xc"].values,
    "Captain": [names[p] for p in values["3xc_player"]],
    "Bench Boost": values["bboost"].values,
    "Free Hit": values["freehit"].values,
})
column_of = {"3xc": "Triple Captain", "bboost": "Bench Boost", "freehit": "Free Hit"}
marks = {(gw, column_of[s.name]) for s, gw in proposal.items()}


def bold(frame: pd.DataFrame) -> pd.DataFrame:
    styles = pd.DataFrame("", index=frame.index, columns=frame.columns)
    for i, gw in enumerate(frame["GW"]):
        for column in column_of.values():
            if (gw, column) in marks:
                styles.iloc[i, frame.columns.get_loc(column)] = "font-weight: bold; background-color: rgba(0, 200, 120, 0.25)"
    return styles


st.dataframe(
    table.style.apply(bold, axis=None).format({c: "{:.1f}" for c in column_of.values()}),
    hide_index=True, width="stretch", height=(len(table) + 1) * 35 + 3,
)
st.caption("Bereken het voorstel elke week opnieuw. Je team verandert en FPL maakt doubles en blanks pas later bekend.")
