"""Risk of a suspension through yellow cards.

A player who reaches a number of yellow cards before a match number of his club
misses the next league match. The tool only shows this risk: the xP does not
change, because the bench usually replaces him for most of his points.
"""

import math

import pandas as pd

# (yellow cards, last league match of the club in which they count)
# Five yellows in the first 19 matches gives a one-match ban. Later thresholds are not added yet,
# see the open points in PLAN.md.
BAN_RULES = [(5, 19)]
RISK_COLUMNS = ["player_id", "cards_needed", "ban_risk", "ban_deadline_gw"]


def _at_least(k: int, mu: float) -> float:
    """Chance of at least k events for a Poisson distribution with mean mu."""
    return 1.0 - sum(math.exp(-mu) * mu**j / math.factorial(j) for j in range(k))


def _club_schedule(fixtures: list[dict]) -> tuple[dict[int, int], dict[int, list[int | None]]]:
    """Per club the number of league matches played and the gameweeks of the matches still to come."""
    played: dict[int, int] = {}
    upcoming: dict[int, list[int | None]] = {}
    for fx in sorted(fixtures, key=lambda f: f["kickoff_time"] or "9999"):
        for team in (fx["team_h"], fx["team_a"]):
            if fx["finished"]:
                played[team] = played.get(team, 0) + 1
            else:
                upcoming.setdefault(team, []).append(fx["event"])
    return played, upcoming


def suspension_risk(bootstrap: dict, fixtures: list[dict], matches: pd.DataFrame, yellow_points: int = -1) -> pd.DataFrame:
    """Per player at risk: yellows still needed for a ban, the chance he gets them, and the last gameweek that counts.

    matches are the model's predictions per match. The expected yellows per match are
    pts_cards divided by the points for a yellow card, so injuries and minutes count.
    """
    played, upcoming = _club_schedule(fixtures)
    yellows = matches.assign(y=matches["pts_cards"] / yellow_points) if not matches.empty else matches
    per_match = yellows.groupby("player_id")["y"].mean() if not matches.empty else pd.Series(dtype=float)

    rows = []
    for p in bootstrap["elements"]:
        team, cards = p["team"], p["yellow_cards"]
        for threshold, last_match in BAN_RULES:
            left = last_match - played.get(team, 0)
            if cards >= threshold or left <= 0:
                continue
            needed = threshold - cards
            if needed > 2:
                break
            events = upcoming.get(team, [])[:left]
            mu = float(per_match.get(p["id"], 0.0)) * len(events)
            rows.append({
                "player_id": p["id"],
                "cards_needed": needed,
                "ban_risk": _at_least(needed, mu),
                "ban_deadline_gw": events[-1] if events else None,
            })
            break
    return pd.DataFrame(rows, columns=RISK_COLUMNS)
