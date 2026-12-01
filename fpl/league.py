"""Mini-league: standings, what rivals own and which captain helps you most in the league.

A rival's team is the team at the last deadline. Transfers and captain changes
for the next gameweek only become visible after the deadline.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Manager:
    entry: int
    team_name: str
    manager: str
    rank: int
    last_rank: int
    total: int
    event_total: int
    picks: tuple[tuple[int, int], ...]  # (player_id, multiplier) for the next gameweek
    chips: tuple[dict, ...]  # chips used this season


def normalised_picks(picks: list[dict]) -> tuple[tuple[int, int], ...]:
    """Multipliers as they will be next gameweek: bench 0, starters 1, captain 2.

    A Bench Boost or Triple Captain from the last gameweek is not repeated.
    """
    result = []
    for pick in picks:
        if pick["position"] > 11:
            multiplier = 0
        elif pick["is_captain"]:
            multiplier = 2
        else:
            multiplier = 1
        result.append((pick["element"], multiplier))
    return tuple(result)


def ownership(managers: list[Manager], me: int) -> pd.DataFrame:
    """Per player: how many rivals own him, start him and captain him.

    eo (effective ownership) is the average multiplier among rivals: 1.0 means
    that, on average, every rival scores his points once.
    """
    rivals = [m for m in managers if m.entry != me]
    rows: dict[int, dict] = {}
    for manager in rivals:
        for pid, multiplier in manager.picks:
            row = rows.setdefault(pid, {"player_id": pid, "owners": 0, "starters": 0, "captains": 0, "eo": 0.0})
            row["owners"] += 1
            row["starters"] += multiplier > 0
            row["captains"] += multiplier == 2
            row["eo"] += multiplier
    frame = pd.DataFrame(list(rows.values()), columns=["player_id", "owners", "starters", "captains", "eo"])
    if rivals:
        frame["eo"] = frame["eo"] / len(rivals)
    return frame


def team_points(samples: dict[int, np.ndarray], picks: tuple[tuple[int, int], ...], n: int) -> np.ndarray:
    total = np.zeros(n)
    for pid, multiplier in picks:
        if multiplier and pid in samples:
            total = total + multiplier * samples[pid]
    return total


def captain_options(
    samples: dict[int, np.ndarray],
    managers: list[Manager],
    me: int,
    starters: list[int],
    candidates: list[int],
    n: int,
) -> pd.DataFrame:
    """For each captain candidate: your expected position after the gameweek and the chance to rise or drop.

    Your eleven is fixed, only the captain changes. Rivals keep the team and
    captain of their last deadline.
    """
    totals = {m.entry: m.total for m in managers}
    current = 1 + sum(total > totals[me] for entry, total in totals.items() if entry != me)
    rival_scores = [totals[m.entry] + team_points(samples, m.picks, n) for m in managers if m.entry != me]
    base = sum((samples.get(p, np.zeros(n)) for p in starters), np.zeros(n))

    rows = []
    for captain in candidates:
        mine = totals[me] + base + samples.get(captain, np.zeros(n))
        position = 1 + sum((score > mine).astype(int) for score in rival_scores)
        rows.append(
            {
                "player_id": captain,
                "exp_position": float(np.mean(position)),
                "p_up": float(np.mean(position < current)),
                "p_down": float(np.mean(position > current)),
            }
        )
    return pd.DataFrame(rows, columns=["player_id", "exp_position", "p_up", "p_down"])


POSITION_TOLERANCE = 0.03  # smaller differences in expected position are simulation noise


def recommend_captain(options: pd.DataFrame, by_xp: list[int], tolerance: float = POSITION_TOLERANCE) -> int:
    """The captain with the best expected position, unless the xP pick is within tolerance of it.

    options is indexed by player_id (from captain_options), by_xp lists the candidates from most xP down.
    """
    best = options["exp_position"].idxmin()
    if options.at[by_xp[0], "exp_position"] - options.at[best, "exp_position"] < tolerance:
        return by_xp[0]
    return int(best)
