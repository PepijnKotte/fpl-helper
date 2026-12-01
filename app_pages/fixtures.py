import streamlit as st

from fpl import ui
from fpl.fixtures import fixture_matrix, fixture_summary, fixtures_by_team, upcoming_events

boot, fix = ui.general()
bootstrap = boot.data

st.title("Fixtures")

horizon = st.slider("Aantal gameweeks vooruit", 1, 10, 5)
events = upcoming_events(bootstrap, horizon)
if not events:
    st.info("Er zijn geen gameweeks meer dit seizoen.")
    st.stop()

by_team = fixtures_by_team(bootstrap, fix.data, events)
labels, difficulty = fixture_matrix(bootstrap, by_team)

names = {team["id"]: team["name"] for team in bootstrap["teams"]}
summary = fixture_summary(by_team).rename(index=names)
order = summary.sort_values(["fdr_avg", "n_fixtures"], ascending=[True, False]).index
labels, difficulty, summary = labels.loc[order], difficulty.loc[order], summary.loc[order]

table = labels.copy()
table.insert(0, "Wedstr.", summary["n_fixtures"])
table.insert(0, "Gem. FDR", summary["fdr_avg"])
gw_columns = list(labels.columns)

st.caption(
    "Gesorteerd van makkelijkste naar moeilijkste programma. H is thuis, A is uit. "
    "Een - is een blank gameweek, twee wedstrijden met een + is een double gameweek."
)
st.dataframe(
    table.style.apply(ui.fdr_style(difficulty), subset=gw_columns).format({"Gem. FDR": "{:.2f}"}),
    width="stretch",
    height=(len(table) + 1) * 35 + 3,
)
