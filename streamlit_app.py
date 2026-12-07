import streamlit as st

from fpl import ui
from fpl.api import FplUnavailable

st.set_page_config(page_title="FPL-helper", page_icon=":material/sports_soccer:", layout="wide")

page = st.navigation(
    [
        st.Page("app_pages/deze_gameweek.py", title="Deze gameweek", icon=":material/today:", default=True),
        st.Page("app_pages/spelers.py", title="Spelers", icon=":material/groups:"),
        st.Page("app_pages/fixtures.py", title="Fixtures", icon=":material/calendar_month:"),
        st.Page("app_pages/mijn_team.py", title="Mijn team", icon=":material/shield:"),
        st.Page("app_pages/transfers.py", title="Transfers", icon=":material/swap_horiz:"),
        st.Page("app_pages/speler_halen.py", title="Speler halen", icon=":material/person_search:"),
        st.Page("app_pages/opgeslagen_teams.py", title="Opgeslagen teams", icon=":material/bookmarks:"),
        st.Page("app_pages/mini_league.py", title="Mini-league", icon=":material/leaderboard:"),
        st.Page("app_pages/chips.py", title="Chips", icon=":material/style:"),
    ]
)

ui.start_run()
try:
    boot, _ = ui.load_general()
except FplUnavailable as exc:
    st.error(f"FPL is niet bereikbaar en er is nog geen opgeslagen data. Probeer het later opnieuw. ({exc})")
    st.stop()

ui.sidebar(boot)
page.run()
