import pandas as pd
import streamlit as st

from fpl import league as lg
from fpl import ui
from fpl.fixtures import current_event_id, next_event_id, upcoming_events
from fpl.team import chip_status

HORIZON = 5

boot, fix = ui.general()
bootstrap = boot.data
current, upcoming = current_event_id(bootstrap), next_event_id(bootstrap)

st.title("Mini-league")
players = ui.players_for(boot, fix, HORIZON)
team = ui.require_team(bootstrap, players)
loaded = ui.load_league(bootstrap)
if loaded is None:
    st.info("Vul het league-ID van je mini-league in de zijbalk in. Je vindt het in de URL van de league onder Leagues.")
    st.stop()
league_name, managers = loaded
me = team.entry["id"]
if me not in {m.entry for m in managers}:
    st.warning("Je team staat niet in deze league.")
    st.stop()
st.caption(f"{league_name}, {len(managers)} teams. Rivalen hebben het team van de deadline van GW{current}.")
by_id = players.set_index("id")
mine = next(m for m in managers if m.entry == me)

# 1. Standings
st.subheader("Stand")


def movement(m: lg.Manager) -> str:
    if not m.last_rank or m.last_rank == m.rank:
        return ""
    return f"▲{m.last_rank - m.rank}" if m.rank < m.last_rank else f"▼{m.rank - m.last_rank}"


st.dataframe(
    pd.DataFrame([
        {
            "#": m.rank,
            "": movement(m),
            "Team": ("➤ " if m.entry == me else "") + m.team_name,
            "Manager": m.manager,
            "Totaal": m.total,
            f"GW{current}": m.event_total,
            "Verschil": m.total - mine.total,
        }
        for m in sorted(managers, key=lambda m: m.rank)
    ]),
    column_config={"Verschil": st.column_config.NumberColumn(format="%+d", help="Ten opzichte van jou")},
    hide_index=True,
    width="stretch",
)

# 2. Captain for the league
st.subheader(f"Captain voor de league in GW{upcoming}")
gws = upcoming_events(bootstrap, HORIZON)
with_transfers = st.toggle("Met het transferadvies", value=True, key="league_with_transfers")
squad_ids, lineup, _ = ui.planned_lineup(boot, fix, players, team, gws, with_transfers)

best_league, options, ownership = ui.league_captain(boot, fix, managers, me, players, squad_ids, lineup, upcoming, HORIZON)
owned = ownership
candidates = options.index.tolist()
best_xp = candidates[0]
if best_league == best_xp:
    st.success(
        f"**{by_id.at[best_xp, 'name']}** is ook voor je mini-league de beste captain. "
        f"Je verwachte positie na GW{upcoming} is {options.at[best_xp, 'exp_position']:.1f}."
    )
else:
    st.success(
        f"Voor je mini-league is **{by_id.at[best_league, 'name']}** de beste captain, "
        f"met een verwachte positie van {options.at[best_league, 'exp_position']:.2f}. "
        f"{by_id.at[best_xp, 'name']} heeft de meeste xP, maar geeft een verwachte positie van "
        f"{options.at[best_xp, 'exp_position']:.2f}."
    )
n_rivals = len(managers) - 1
st.dataframe(
    pd.DataFrame([
        {
            "Captain": by_id.at[c, "name"],
            "xP": by_id.at[c, "xp_next"],
            "Captain bij rivalen": f"{int(owned['captains'].get(c, 0))} van {n_rivals}",
            "Verwachte positie": options.at[c, "exp_position"],
            "Kans omhoog": options.at[c, "p_up"],
            "Kans omlaag": options.at[c, "p_down"],
        }
        for c in candidates
    ]),
    column_config={
        "xP": st.column_config.NumberColumn(format="%.1f"),
        "Verwachte positie": st.column_config.NumberColumn(format="%.2f"),
        "Kans omhoog": st.column_config.NumberColumn(format="percent", help="Kans dat je na deze gameweek hoger staat"),
        "Kans omlaag": st.column_config.NumberColumn(format="percent", help="Kans dat je na deze gameweek lager staat"),
    },
    hide_index=True,
    width="stretch",
)
st.caption(
    f"Verschillen in verwachte positie kleiner dan {lg.POSITION_TOLERANCE} zijn toeval in de simulatie. "
    "Dan blijft de captain met de meeste xP het advies. "
    "Een captain die je rivalen ook hebben, is veilig: als hij scoort, scoren zij ook. "
    "Een captain die zij niet hebben, is een gok: je kunt meer winnen, maar ook meer verliezen."
)

# 3. Threats and differentials
xp_cols = ["name", "team", "position", "xp_next"]
threats = ownership[~ownership.index.isin(squad_ids) & (ownership["starters"] > 0)].copy()
threats = threats.join(by_id[xp_cols], how="inner")
threats["threat"] = threats["eo"] * threats["xp_next"]
st.subheader("Bedreigingen")
st.caption("Spelers die je rivalen opstellen en jij niet. Als zij scoren, verlies je punten op je rivalen.")
st.dataframe(
    threats.sort_values("threat", ascending=False).head(8)[["name", "team", "position", "xp_next", "starters", "captains", "threat"]],
    column_config={
        **ui.player_columns(next_gw=upcoming),
        "starters": st.column_config.NumberColumn("Opgesteld", help=f"Bij hoeveel van de {n_rivals} rivalen"),
        "captains": st.column_config.NumberColumn("Captain", help="Bij hoeveel rivalen hij captain is"),
        "threat": st.column_config.NumberColumn("Risico", format="%.1f", help="xP keer gemiddeld eigendom bij rivalen"),
    },
    hide_index=True,
    width="stretch",
)

st.subheader("Jouw differentials")
st.caption("Spelers in je elf die weinig rivalen hebben. Als zij scoren, loop je punten in.")
diff = by_id.loc[lineup.starters, xp_cols].join(ownership[["starters", "eo"]], how="left").fillna({"starters": 0, "eo": 0.0})
diff["edge"] = (1 - diff["eo"]) * diff["xp_next"]
st.dataframe(
    diff[diff["eo"] < 0.5].sort_values("edge", ascending=False)[["name", "team", "position", "xp_next", "starters", "edge"]],
    column_config={
        **ui.player_columns(next_gw=upcoming),
        "starters": st.column_config.NumberColumn("Opgesteld", help=f"Bij hoeveel van de {n_rivals} rivalen"),
        "edge": st.column_config.NumberColumn("Voordeel", format="%.1f", help="xP keer het deel van je rivalen dat hem niet heeft"),
    },
    hide_index=True,
    width="stretch",
)

# 4. Chips
st.subheader("Chips")
rows = []
for m in sorted(managers, key=lambda m: m.rank):
    available = [c.label for c in chip_status(bootstrap["chips"], list(m.chips), upcoming) if c.available]
    rows.append({"Team": m.team_name, "Nog beschikbaar": ", ".join(available) if available else "geen"})
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
