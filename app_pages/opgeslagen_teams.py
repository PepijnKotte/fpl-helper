import pandas as pd
import streamlit as st

from fpl import api, ui
from fpl import saves as sv
from fpl import transfers as tr
from fpl.fixtures import next_event_id, upcoming_events
from fpl.lineup import XI_MAX, XI_MIN, best_lineup
from fpl.pitch import pitch
from fpl.player_view import show_player

SLOTS = ["GKP"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
POSITION_NAMES = {"GKP": "Keepers", "DEF": "Verdedigers", "MID": "Middenvelders", "FWD": "Aanvallers"}

boot, fix = ui.general()
bootstrap = boot.data
players = ui.players_for(boot, fix)
team = ui.require_team(bootstrap, players)
by_id = players.set_index("id")
names = by_id["name"].to_dict()
positions = by_id["position"].to_dict()
upcoming = next_event_id(bootstrap)
lives = st.session_state["lives"][0]

st.title("Opgeslagen teams")
st.caption(
    "Bouw een team en sla het op, zodat je later ziet hoeveel punten het had gehaald. Een opgeslagen team houdt "
    "dezelfde opstelling en captain en wordt nooit gewisseld. Wel krijgt het de automatische wissels van FPL: een "
    "basisspeler zonder minuten wordt vervangen door de eerste bankspeler die wel speelde."
)

try:
    teams = ui.saved_teams()
except sv.SaveStoreError as exc:
    st.error(f"De opgeslagen teams zijn nu niet op te halen. ({exc})")
    st.stop()
store = st.session_state["save_store"]
if isinstance(store, sv.LocalStore):
    st.caption(
        "De teams staan in een lokaal bestand. Online verdwijnen ze bij een herstart van de app. "
        "Zet een GitHub-token in de secrets om ze in een Gist te bewaren (zie de README)."
    )

overview_tab, build_tab = st.tabs(["Overzicht", "Team bouwen"])


def own_history(team_id: int) -> list[dict]:
    if team_id == team.entry["id"]:
        return team.history["current"]
    return ui.load_team(f"history:{team_id}", lambda: api.entry_history(team_id))["current"]


# 1. Overview of saved teams
with overview_tab:
    if not teams:
        st.info("Je hebt nog geen teams opgeslagen. Bouw er een in het tabblad Team bouwen.")
    else:
        results = {t.id: sv.compare(t, lives, own_history(t.team_id), positions) for t in teams}
        rows = []
        for t in teams:
            frame = results[t.id]
            rows.append(
                {
                    "Naam": t.name,
                    "Gemaakt": pd.Timestamp(t.created_at).strftime("%d-%m %H:%M"),
                    "Vanaf": f"GW{t.first_gw}",
                    "Transfers": t.transfers,
                    "GW's": len(frame),
                    "Opgeslagen": int(frame["saved"].sum()),
                    "Mijn team": int(frame["own"].sum()) if len(frame) else 0,
                    "Verschil": int(frame["difference"].sum()) if len(frame) else 0,
                }
            )
        st.dataframe(
            pd.DataFrame(rows),
            column_config={
                "Transfers": st.column_config.NumberColumn(help="Spelers die anders waren dan in je team bij het opslaan"),
                "GW's": st.column_config.NumberColumn(help="Gameweeks die klaar zijn sinds het opslaan"),
                "Opgeslagen": st.column_config.NumberColumn(help="Punten van het opgeslagen team, zonder hits"),
                "Mijn team": st.column_config.NumberColumn(help="Punten van je echte team in dezelfde gameweeks, min de hits"),
                "Verschil": st.column_config.NumberColumn(format="%+d", help="Opgeslagen min Mijn team"),
            },
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "Alleen gameweeks die klaar zijn tellen mee. Je eigen punten zijn je echte punten in FPL, met je chips "
            "en min je hits. Het opgeslagen team heeft geen hits."
        )

        chosen = st.selectbox(
            "Bekijk een team", [t.id for t in teams], format_func=lambda i: next(t.name for t in teams if t.id == i),
        )
        saved = next(t for t in teams if t.id == chosen)
        frame = results[saved.id]
        if frame.empty:
            st.info(f"**{saved.name}** telt vanaf GW{saved.first_gw}. Die gameweek is nog niet klaar.")
        else:
            per_gw = frame.assign(cumulative=frame["difference"].cumsum())
            c1, c2 = st.columns([2, 3])
            c1.dataframe(
                per_gw.rename(columns={"gw": "GW", "saved": "Opgeslagen", "own": "Mijn team", "difference": "Verschil",
                                       "cumulative": "Totaal verschil"}),
                column_config={
                    "GW": st.column_config.NumberColumn(format="GW%d"),
                    "Verschil": st.column_config.NumberColumn(format="%+d"),
                    "Totaal verschil": st.column_config.NumberColumn(format="%+d"),
                },
                hide_index=True,
                width="stretch",
            )
            c2.line_chart(
                per_gw.set_index("gw")[["saved", "own"]].cumsum().rename(columns={"saved": saved.name, "own": "Mijn team"}),
                x_label="Gameweek",
                y_label="Punten sinds opslaan",
            )

        # Points per player since saving, with the substitutions per gameweek.
        scores = [sv.score_gameweek(saved, gw, lives[gw], positions) for gw in frame["gw"]]
        player_points = {p: 0 for p in saved.squad}
        for gw in frame["gw"]:
            stats = {e["id"]: e["stats"] for e in lives[gw]["elements"]}
            for p in saved.squad:
                player_points[p] += stats.get(p, {}).get("total_points", 0)
        roles = {saved.captain: "C", saved.vice_captain: "VC"}
        squad_rows = [
            {
                "": roles.get(p, "Bank" if p in saved.bench else ""),
                "Speler": names.get(p, str(p)),
                "Pos": positions.get(p, ""),
                "Team": by_id.at[p, "team"] if p in by_id.index else "",
                "Punten": player_points[p],
            }
            for p in saved.squad
        ]
        squad_table = pd.DataFrame(squad_rows)
        if frame.empty:  # no finished gameweek yet, so only the squad
            squad_table = squad_table.drop(columns="Punten")
        st.dataframe(
            squad_table,
            column_config={"Punten": st.column_config.NumberColumn(help="Punten sinds het opslaan, zonder captain")},
            hide_index=True,
            width="stretch",
        )
        sub_lines = [
            f"GW{s.gw}: " + ", ".join(f"{names.get(o, o)} → {names.get(i, i)}" for o, i in s.subs)
            for s in scores if s.subs
        ]
        if sub_lines:
            st.caption("Automatische wissels: " + "; ".join(sub_lines) + ".")
        st.caption(
            f"Gemaakt op {pd.Timestamp(saved.created_at).strftime('%d-%m-%Y %H:%M')} met £{saved.bank / 10:.1f}m in de bank."
        )

        with st.popover("Team verwijderen", icon=":material/delete:"):
            st.write(f"Weet je zeker dat je **{saved.name}** wil verwijderen?")
            if st.button("Verwijderen", type="primary", key=f"delete_{saved.id}"):
                try:
                    ui.write_saved_teams([t for t in teams if t.id != saved.id])
                except sv.SaveStoreError as exc:
                    st.error(f"Verwijderen is niet gelukt. ({exc})")
                else:
                    st.rerun()


# 2. Build a team
def _fill(ids: list[int]) -> None:
    ordered = sorted(ids, key=lambda p: SLOTS.index(positions[p]))
    for i, pid in enumerate(ordered):
        st.session_state[f"build_{i}"] = pid


def _reset() -> None:
    _fill(team.squad["id"].tolist())


def _wildcard() -> None:
    gws = upcoming_events(bootstrap, 5)
    option = ui.best_squad_for(boot, fix, players, team, gws)
    if option is None:
        st.session_state["build_message"] = "Er is geen geldige selectie gevonden."
        return
    squad_ids = [p for p in team.squad["id"] if p not in option.out_ids] + list(option.in_ids)
    _fill(squad_ids)


with build_tab:
    if upcoming is None:
        st.info("Er zijn geen gameweeks meer dit seizoen.")
        st.stop()
    if saved_name := st.session_state.pop("build_saved", None):
        st.success(f"**{saved_name}** is opgeslagen en telt vanaf GW{upcoming}. Je ziet hem in het Overzicht.")
    if st.session_state.get("build_for") != team.entry["id"]:
        st.session_state["build_for"] = team.entry["id"]
        _reset()

    st.caption(
        f"Begin met je eigen team of met het beste wildcardteam voor de komende vijf gameweeks, en pas het aan per "
        f"positie. Het team telt vanaf GW{upcoming}. De spelers staan per positie op xP over vijf gameweeks."
    )
    b1, b2, _ = st.columns([1, 1, 2])
    b1.button("Mijn team", icon=":material/undo:", on_click=_reset, width="stretch")
    b2.button("Beste wildcardteam", icon=":material/auto_awesome:", on_click=_wildcard, width="stretch")
    if message := st.session_state.pop("build_message", None):
        st.warning(message)

    for position in ["GKP", "DEF", "MID", "FWD"]:
        options = players[players["position"] == position].sort_values("xp_total", ascending=False)["id"].tolist()
        slots = [i for i, pos in enumerate(SLOTS) if pos == position]
        st.markdown(f"**{POSITION_NAMES[position]}**")
        columns = st.columns(len(slots))
        for column, i in zip(columns, slots):
            column.selectbox(
                f"{position} {i}",
                options,
                key=f"build_{i}",
                label_visibility="collapsed",
                format_func=lambda p: f"{names[p]} ({by_id.at[p, 'team']}, £{by_id.at[p, 'price']:.1f}m, "
                f"{by_id.at[p, 'xp_total']:.1f})",
            )

    squad_ids = [st.session_state[f"build_{i}"] for i in range(len(SLOTS))]
    own_ids = team.squad["id"].tolist()
    sell = team.squad.set_index("id")["sell_cost"].to_dict()
    budget = team.bank + sum(sell.values())
    cost = sum(sell[p] if p in sell else int(by_id.at[p, "now_cost"]) for p in squad_ids)
    bank_after = budget - cost
    changed = len(set(squad_ids) - set(own_ids))

    problems = []
    if len(set(squad_ids)) < len(squad_ids):
        problems.append("Er staat een speler dubbel in het team.")
    clubs = by_id.loc[squad_ids, "team"].value_counts()
    for club, count in clubs[clubs > tr.MAX_PER_CLUB].items():
        problems.append(f"Er staan {count} spelers van {club} in, het maximum is {tr.MAX_PER_CLUB}.")
    if bank_after < 0:
        problems.append(f"Het team is £{-bank_after / 10:.1f}m te duur.")

    m1, m2, m3 = st.columns(3)
    m1.metric("In de bank", f"£{bank_after / 10:.1f}m", help=f"Je budget is £{budget / 10:.1f}m: je bank plus de verkoopwaarde van je team")
    m2.metric("Andere spelers", changed, help="Spelers die niet in je huidige team staan")

    if problems:
        for problem in problems:
            st.error(problem)
        st.stop()

    squad = players[players["id"].isin(squad_ids)]
    proposal = best_lineup(squad)
    starters = st.multiselect(
        "Basiself", squad_ids, default=proposal.starters, format_func=names.get, max_selections=11,
        key=f"starters_{'-'.join(map(str, sorted(squad_ids)))}",
        help="De tool stelt de elf met de meeste xP voor de volgende gameweek voor. Dit blijft de opstelling in "
        "elke gameweek.",
    )
    counts = by_id.loc[starters, "position"].value_counts()
    formation_ok = len(starters) == 11 and all(
        XI_MIN[pos] <= counts.get(pos, 0) <= XI_MAX[pos] for pos in XI_MIN
    )
    if not formation_ok:
        st.error("Kies elf basisspelers met een keeper, minstens drie verdedigers, twee middenvelders en een aanvaller.")
        st.stop()

    xp_next = by_id["xp_next"]
    rest = [p for p in squad_ids if p not in starters]
    bench = sorted(rest, key=lambda p: (positions[p] != "GKP", -xp_next[p]))
    by_xp = sorted(starters, key=lambda p: -xp_next[p])
    c1, c2 = st.columns(2)
    captain = c1.selectbox("Captain", by_xp, format_func=names.get, key=f"captain_{'-'.join(map(str, sorted(starters)))}")
    vice = c2.selectbox(
        "Vice-captain", [p for p in by_xp if p != captain], format_func=names.get,
        key=f"vice_{'-'.join(map(str, sorted(starters)))}",
    )

    def five_gw_xp(xi: list[int], cap: int) -> float:
        return float(by_id.loc[xi, "xp_total"].sum() + by_id.at[cap, "xp_total"])

    own_lineup = best_lineup(players[players["id"].isin(own_ids)])
    built_xp = five_gw_xp(starters, captain)
    own_xp = five_gw_xp(own_lineup.starters, own_lineup.captain)
    m3.metric(
        "xP 5 GW", f"{built_xp:.1f}", f"{built_xp - own_xp:+.1f} t.o.v. mijn team",
        help="De xP van deze elf plus de captain over de komende vijf gameweeks, met een vaste opstelling. "
        "Je eigen team staat in zijn beste opstelling voor de volgende gameweek.",
    )

    clicked = pitch(
        bootstrap, players, starters, bench, captain, vice, title=f"GW{upcoming}",
        stats=[("xP GW", f"{xp_next[starters].sum() + xp_next[captain]:.1f}"), ("Bank", f"£{bank_after / 10:.1f}m")],
        key="build_pitch",
    )
    if clicked:
        show_player(clicked)

    name = st.text_input("Naam", value=f"Team GW{upcoming}", max_chars=40)
    if st.button("Team opslaan", type="primary", icon=":material/save:"):
        saved = sv.SavedTeam(
            name=name.strip() or f"Team GW{upcoming}",
            team_id=int(team.entry["id"]),
            first_gw=upcoming,
            starters=[int(p) for p in starters],
            bench=[int(p) for p in bench],
            captain=int(captain),
            vice_captain=int(vice),
            bank=int(bank_after),
            transfers=changed,
        )
        try:
            ui.write_saved_teams([*teams, saved])
        except sv.SaveStoreError as exc:
            st.error(f"Opslaan is niet gelukt. ({exc})")
        else:
            st.session_state["build_saved"] = saved.name
            st.rerun()
