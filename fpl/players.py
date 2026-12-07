"""One table with all players and the stats the app shows."""

import pandas as pd

from fpl.fixtures import fixture_summary, fixtures_by_team, upcoming_events

STATUS = {
    "a": "Beschikbaar",
    "d": "Twijfelachtig",
    "i": "Geblesseerd",
    "s": "Geschorst",
    "u": "Niet beschikbaar",
    "n": "Niet speelgerechtigd",
}


def _num(value) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


SET_PIECES = [
    ("penalties_order", "penalty's"),
    ("direct_freekicks_order", "vrije trappen"),
    ("corners_and_indirect_freekicks_order", "corners"),
]


def set_pieces(player: dict) -> str:
    """Which set pieces he takes, as FPL lists them: "1e penalty's, 2e corners". Empty if none."""
    parts = [f"{player[key]}e {label}" for key, label in SET_PIECES if player.get(key)]
    return ", ".join(parts)


def players_frame(bootstrap: dict, fixtures: list[dict], horizon: int = 5) -> pd.DataFrame:
    teams = {team["id"]: team["short_name"] for team in bootstrap["teams"]}
    positions = {t["id"]: t["singular_name_short"] for t in bootstrap["element_types"]}

    rows = []
    for p in bootstrap["elements"]:
        if p.get("removed"):
            continue
        price = p["now_cost"] / 10
        rows.append(
            {
                "id": p["id"],
                "name": p["web_name"],
                "full_name": f"{p['first_name']} {p['second_name']}",
                "team_id": p["team"],
                "team": teams[p["team"]],
                "element_type": p["element_type"],
                "position": positions[p["element_type"]],
                "now_cost": p["now_cost"],
                "price": price,
                "cost_change_start": p["cost_change_start"],
                "total_points": p["total_points"],
                "form": _num(p["form"]),
                "points_per_game": _num(p["points_per_game"]),
                "minutes": p["minutes"],
                "starts": p["starts"],
                "xg": _num(p["expected_goals"]),
                "xa": _num(p["expected_assists"]),
                "xgi": _num(p["expected_goal_involvements"]),
                "xgi90": _num(p["expected_goal_involvements_per_90"]),
                "defcon90": _num(p.get("defensive_contribution_per_90")),
                "points_per_m": round(p["total_points"] / price, 1) if price else None,
                "selected": _num(p["selected_by_percent"]),
                "ep_next": _num(p["ep_next"]),
                "yellow_cards": p["yellow_cards"],
                "penalty_order": p.get("penalties_order"),
                "set_pieces": set_pieces(p),
                "status": STATUS.get(p["status"], p["status"]),
                "chance": p["chance_of_playing_next_round"],
                "news": p["news"],
            }
        )
    frame = pd.DataFrame(rows)

    summary = fixture_summary(fixtures_by_team(bootstrap, fixtures, upcoming_events(bootstrap, horizon)))
    frame = frame.join(summary, on="team_id")
    return frame.sort_values("total_points", ascending=False).reset_index(drop=True)
