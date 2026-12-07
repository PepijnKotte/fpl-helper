"""Everything for the next deadline on one narrow page, so it also reads well on a phone."""

from datetime import datetime

import pandas as pd
import streamlit as st

from fpl import lineup as lu
from fpl import transfers as tr
from fpl import ui
from fpl.fixtures import next_event_id, upcoming_events
from fpl.model import Scoring

HORIZON = 5

boot, fix = ui.general()
bootstrap = boot.data
upcoming = next_event_id(bootstrap)
if upcoming is None:
    st.info("Er zijn geen gameweeks meer dit seizoen.")
    st.stop()

event = next(e for e in bootstrap["events"] if e["id"] == upcoming)
deadline = datetime.fromisoformat(event["deadline_time"].replace("Z", "+00:00"))
left = deadline - datetime.now(deadline.tzinfo)
hours = max(0, int(left.total_seconds() // 3600))
countdown = f"nog {hours // 24} dagen en {hours % 24} uur" if hours >= 24 else f"nog {hours} uur"

st.title(f"GW{upcoming}")
st.caption(f"Deadline {ui.format_deadline(bootstrap, upcoming)}, {countdown}")

players = ui.players_for(boot, fix, HORIZON)
team = ui.require_team(bootstrap, players)
gws = upcoming_events(bootstrap, HORIZON)
by_id = players.set_index("id")

# 1. Transfer
st.subheader("Transfer")
options, _ = ui.transfer_advice(boot, fix, players, team, team.free_transfers, gws)
best = options[0] if options else None
if best is None or best.n_transfers == 0:
    st.success(f"Bewaar je transfer. Volgende week heb je er dan {tr.next_free_transfers(team.free_transfers, 0)}.")
else:
    outs = sorted(best.out_ids, key=lambda p: by_id.at[p, "element_type"])
    ins = sorted(best.in_ids, key=lambda p: by_id.at[p, "element_type"])
    lines = [f"- {by_id.at[o, 'name']} → **{by_id.at[i, 'name']}**" for o, i in zip(outs, ins)]
    hit = f", hit -{best.hit}" if best.hit else ""
    st.success("\n".join(lines) + f"\n\n{best.gain:+.1f} xP over {len(gws)} gameweeks{hit}.")
st.caption(
    f"Uitgaande van {team.free_transfers} vrije transfers (schatting). "
    "Als dat niet klopt, kies het juiste aantal op de pagina Transfers."
)
with_transfers = st.toggle("Opstelling met deze transfers", value=bool(best and best.n_transfers), key="with_transfers")
squad_ids, lineup, _ = ui.planned_lineup(boot, fix, players, team, gws, with_transfers)

# 2. Captain
next_matches = ui.matches_for(boot, fix, HORIZON)
next_matches = next_matches[(next_matches["gw"] == upcoming) & next_matches["player_id"].isin(squad_ids)]
sim = lu.simulate(next_matches, Scoring.from_bootstrap(bootstrap)).set_index("player_id")

st.subheader("Captain")
cap, vice = lineup.captain, lineup.vice_captain


def chances(pid: int) -> str:
    if pid not in sim.index:
        return "speelt niet"
    return f"{sim.at[pid, 'p_haul']:.0%} kans op 10+, {sim.at[pid, 'p_blank']:.0%} kans op 2 of minder"


c1, c2 = st.columns(2)
c1.metric("Captain", by_id.at[cap, "name"], f"{by_id.at[cap, 'xp_next']:.1f} xP", delta_color="off")
c1.caption(chances(cap))
c2.metric("Vice-captain", by_id.at[vice, "name"], f"{by_id.at[vice, 'xp_next']:.1f} xP", delta_color="off")
c2.caption(chances(vice))

loaded = ui.load_league(bootstrap)
if loaded:
    _, managers = loaded
    me = team.entry["id"]
    if me in {m.entry for m in managers}:
        league_pick, league_options, _ = ui.league_captain(boot, fix, managers, me, players, squad_ids, lineup, upcoming, HORIZON)
        position = league_options.at[league_pick, "exp_position"]
        if league_pick == cap:
            st.caption(f"Ook voor je mini-league de beste keuze, met een verwachte positie van {position:.1f}.")
        else:
            st.warning(
                f"Voor je mini-league is {by_id.at[league_pick, 'name']} beter als captain "
                f"(verwachte positie {position:.2f}). Zie de pagina Mini-league."
            )

with st.expander("Andere kandidaten"):
    starters = by_id.loc[lineup.starters].sort_values("xp_next", ascending=False).head(6)
    st.dataframe(
        pd.DataFrame({
            "Speler": starters["name"],
            "xP": starters["xp_next"],
            "10+": [sim.at[p, "p_haul"] if p in sim.index else 0.0 for p in starters.index],
            "2 of minder": [sim.at[p, "p_blank"] if p in sim.index else 1.0 for p in starters.index],
        }),
        column_config={
            "xP": st.column_config.NumberColumn(format="%.1f"),
            "10+": st.column_config.NumberColumn(format="percent", help="Kans op 10 punten of meer, zonder captainbonus"),
            "2 of minder": st.column_config.NumberColumn(format="percent", help="Kans op 2 punten of minder"),
        },
        hide_index=True,
        width="stretch",
    )

# 3. Lineup
st.subheader(f"Opstelling {lineup.formation}")
st.caption(f"{lineup.xp:.1f} xP voor je elf plus de captain")


def player_line(pid: int) -> str:
    p = by_id.loc[pid]
    role = " (C)" if pid == cap else " (VC)" if pid == vice else ""
    fixture = p["next_fixtures"].split(", ")[0]
    warning = " ⚠️" if p["status"] != "Beschikbaar" else ""
    card = " 🟨" if p["cards_needed"] == 1 else ""
    return f"**{p['name']}**{role}{warning}{card} · {fixture} · {p['xp_next']:.1f}"


for position in lu.POSITION_ORDER:
    ids = [p for p in lineup.starters if by_id.at[p, "position"] == position]
    st.markdown(f"**{position}**  \n" + "  \n".join(player_line(p) for p in ids))

st.markdown("**Bank**  \n" + "  \n".join(f"{i + 1}. {player_line(p)}" for i, p in enumerate(lineup.bench)))
if ui.card_warnings(by_id.loc[squad_ids]):
    st.caption("🟨 Nog een gele kaart en hij is een wedstrijd geschorst. Zie Mijn team voor de kans daarop.")

# 4. What to change compared to the last deadline
current_starters = set(team.squad.loc[~team.squad["bench"], "id"])
new_starters = set(lineup.starters)
to_bench = [p for p in current_starters - new_starters if p in squad_ids]
to_start = [p for p in new_starters - current_starters if p in set(team.squad["id"])]
changes = []
if to_start:
    changes.append("In de basis: " + ", ".join(by_id.at[p, "name"] for p in to_start) + ".")
if to_bench:
    changes.append("Naar de bank: " + ", ".join(by_id.at[p, "name"] for p in to_bench) + ".")
old_cap = team.squad.loc[team.squad["role"] == "C", "id"]
if old_cap.empty or int(old_cap.iloc[0]) != cap:
    changes.append(f"Captain wordt {by_id.at[cap, 'name']}.")
st.subheader("Aanpassen in FPL")
st.write(" ".join(changes) if changes else "Je opstelling en captain kunnen blijven zoals ze zijn.")
st.caption(f"Vergeleken met je team bij de deadline van GW{team.current}.")
