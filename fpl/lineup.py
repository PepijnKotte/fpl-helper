"""Starting eleven, bench order and captain for one gameweek.

The eleven is the selection with the most xP within the FPL formation rules.
For the captain the mean alone is not enough: a simulation of each player's
points shows how often he hauls (10 points or more) and how often he blanks
(2 points or fewer), so you can see how safe a choice is.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from fpl.model import SAVES_PER_POINT, Scoring

XI_MIN = {"GKP": 1, "DEF": 3, "MID": 2, "FWD": 1}
XI_MAX = {"GKP": 1, "DEF": 5, "MID": 5, "FWD": 3}
POSITION_ORDER = ["GKP", "DEF", "MID", "FWD"]
HAUL = 10
BLANK = 2
SIMULATIONS = 20_000


@dataclass(frozen=True)
class Lineup:
    starters: list[int]  # in position order
    bench: list[int]  # bench goalkeeper first, then outfield players in order of xP
    captain: int
    vice_captain: int
    formation: str
    xp: float  # starters plus captain


def best_lineup(squad: pd.DataFrame, xp_column: str = "xp_next") -> Lineup:
    """squad needs id, position and xp_column, with fifteen players.

    First the minimum per position is filled with the best players of that
    position. Then the remaining places go to the best of the rest, as long as
    a position stays under its maximum. This gives the eleven with the most xP.
    """
    frame = squad.sort_values(xp_column, ascending=False)
    starters: list[int] = []
    count = dict.fromkeys(XI_MIN, 0)
    for position, minimum in XI_MIN.items():
        best = frame[frame["position"] == position].head(minimum)
        starters += best["id"].tolist()
        count[position] += len(best)
    for _, row in frame[~frame["id"].isin(starters)].iterrows():
        if len(starters) == 11:
            break
        if count[row["position"]] < XI_MAX[row["position"]]:
            starters.append(row["id"])
            count[row["position"]] += 1

    rest = frame[~frame["id"].isin(starters)]
    bench = rest[rest["position"] == "GKP"]["id"].tolist() + rest[rest["position"] != "GKP"]["id"].tolist()

    xp = frame.set_index("id")[xp_column]
    by_xp = sorted(starters, key=lambda p: -xp[p])
    position_of = frame.set_index("id")["position"]
    ordered = sorted(starters, key=lambda p: (POSITION_ORDER.index(position_of[p]), -xp[p]))
    formation = "-".join(str(count[p]) for p in ("DEF", "MID", "FWD"))
    return Lineup(ordered, bench, by_xp[0], by_xp[1], formation, float(xp[starters].sum() + xp[by_xp[0]]))


def simulate(matches: pd.DataFrame, scoring: Scoring, n: int = SIMULATIONS, seed: int = 0) -> pd.DataFrame:
    """Per player the mean, the chance of HAUL or more and of BLANK or fewer, see simulate_samples."""
    return pd.DataFrame(
        [
            {
                "player_id": pid,
                "sim_mean": pts.mean(),
                "p_haul": (pts >= HAUL).mean(),
                "p_blank": (pts <= BLANK).mean(),
            }
            for pid, pts in simulate_samples(matches, scoring, n, seed).items()
        ],
        columns=["player_id", "sim_mean", "p_haul", "p_blank"],
    )


def simulate_samples(matches: pd.DataFrame, scoring: Scoring, n: int = SIMULATIONS, seed: int = 0) -> dict[int, np.ndarray]:
    """Simulate the points of each player in one gameweek, n times.

    matches comes from model.predict_matches: a row per player per match. Per
    match the simulation draws:

    - whether a player plays, and whether he plays 60 minutes or more;
    - his goals and assists, and the goals his team concedes (Poisson);
    - whether he reaches the defensive contribution threshold;
    - his saves (Poisson, a point per three) and a yellow card;
    - bonus only in simulations where he scores, assists or keeps a clean sheet,
      because that is when FPL hands it out. The size is set so the average
      bonus equals the model's expected bonus.

    Returns per player an array with the n simulated scores. Players are
    simulated independently, also when they play in the same match.
    """
    rng = np.random.default_rng(seed)
    totals: dict[int, np.ndarray] = {}
    for row in matches.itertuples(index=False):
        if row.p_any <= 0:
            totals[row.player_id] = totals.get(row.player_id, 0) + np.zeros(n)
            continue
        pos = row.position
        u = rng.random(n)
        plays, long = u < row.p_any, u < row.p60
        goals = rng.poisson(row.exp_goals / row.p_any, n) * plays
        assists = rng.poisson(row.exp_assists / row.p_any, n) * plays
        conceded = rng.poisson(row.mu, n)
        clean_sheet = long & (conceded == 0)
        defcon = long & (rng.random(n) < row.defcon_rate)
        saves = rng.poisson(max(row.pts_saves, 0) * SAVES_PER_POINT / max(scoring.saves, 1) / row.p_any, n) * plays
        yellow = plays & (rng.random(n) < min(1.0, -row.pts_cards / row.p_any))

        returns = (goals + assists > 0) | (clean_sheet & (scoring.clean_sheets[pos] >= 4))
        share = returns.mean()
        bonus = returns * (min(3.0, row.pts_bonus / share) if share > 0 else 0.0)

        points = (
            plays * scoring.short_play
            + long * (scoring.long_play - scoring.short_play)
            + goals * scoring.goals[pos]
            + assists * scoring.assists
            + clean_sheet * scoring.clean_sheets[pos]
            + long * (conceded // 2) * scoring.goals_conceded[pos]
            + defcon * scoring.defcon[pos]
            + (saves // SAVES_PER_POINT) * scoring.saves
            + yellow * scoring.yellow
            + bonus
        )
        totals[row.player_id] = totals.get(row.player_id, 0) + points
    return totals


def apply_transfers(squad_ids: list[int], out_ids: tuple[int, ...], in_ids: tuple[int, ...]) -> list[int]:
    return [p for p in squad_ids if p not in out_ids] + list(in_ids)
