"""Transfer advice: which transfers give the most expected points over the next gameweeks.

For a number of transfers n, a mixed integer program picks the best fifteen
players that can be reached from the current squad with exactly n transfers.
Per gameweek it also picks the best eleven and a captain, because only those
score. The value of a squad is the xP of the eleven plus the captain, summed
over the gameweeks. Bench players count for a small part, as cover.

The transfers are made now and kept for all gameweeks in the horizon. Later
transfers are not planned.
"""

from dataclasses import dataclass

import pandas as pd
import pulp

SQUAD_COUNTS = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}
XI_MIN = {"GKP": 1, "DEF": 3, "MID": 2, "FWD": 1}
MAX_PER_CLUB = 3
HIT = 4
MAX_FREE_TRANSFERS = 5
FT_VALUE = 1.5  # what a saved free transfer is worth in xP, a common rule of thumb
BENCH_WEIGHT = 0.1
POOL_PER_POSITION = 30
TIME_LIMIT = 20


@dataclass(frozen=True)
class Option:
    n_transfers: int
    out_ids: tuple[int, ...]
    in_ids: tuple[int, ...]
    xp: float  # xP of the eleven plus the captain over the horizon
    hit: int
    bank_after: int  # in tenths
    gain: float = 0.0  # xp minus the xp without transfers, minus the hit
    score: float = 0.0  # gain plus the change in the value of saved free transfers


def next_free_transfers(free_transfers: int, n: int) -> int:
    return min(max(free_transfers - n, 0) + 1, MAX_FREE_TRANSFERS)


def _pool(players: pd.DataFrame, squad_ids: set[int], gws: list[int], exclude_in: set[int],
          must_in: set[int] = frozenset()) -> pd.DataFrame:
    """The current squad, the players that must come in and the best other players per position.

    Only the best players per position are added, to keep the program small.
    """
    xp_cols = [f"xp_{gw}" for gw in gws]
    frame = players.assign(_xp=players[xp_cols].sum(axis=1))
    others = frame[~frame["id"].isin(squad_ids) & ~frame["id"].isin(exclude_in)]
    best = others.sort_values("_xp", ascending=False).groupby("position").head(POOL_PER_POSITION)
    fixed = frame[frame["id"].isin(squad_ids) | frame["id"].isin(must_in)]
    return pd.concat([fixed, best]).drop_duplicates("id").set_index("id")


def solve(
    players: pd.DataFrame,
    squad: pd.DataFrame,
    bank: int,
    gws: list[int],
    n: int | None,
    exclude_in: set[int] = frozenset(),
    keep: set[int] = frozenset(),
    forbid: list[tuple[int, ...]] = (),
    must_in: set[int] = frozenset(),
) -> Option | None:
    """The best squad reachable with exactly n transfers, or None if there is none.

    With n=None the number of transfers is free, as with a Wildcard or Free Hit.

    squad needs the columns id and sell_cost (tenths), players needs id, position,
    team_id, now_cost and xp_<gw> for every gameweek in gws. forbid holds earlier
    sets of incoming players that may not be chosen again (for alternatives).
    must_in holds players that have to be in the new squad.
    """
    squad_ids = set(squad["id"])
    sell = squad.set_index("id")["sell_cost"].to_dict()
    pool = _pool(players, squad_ids, gws, exclude_in, must_in)
    ids = list(pool.index)
    new = [p for p in ids if p not in squad_ids]
    xp = {(p, gw): float(pool.at[p, f"xp_{gw}"]) for p in ids for gw in gws}

    prob = pulp.LpProblem("transfers", pulp.LpMaximize)
    pairs = [(p, gw) for p in ids for gw in gws]
    x = prob.add_variable_dicts("in_squad", ids, cat=pulp.LpBinary)
    s = prob.add_variable_dicts("starts", pairs, cat=pulp.LpBinary)
    c = prob.add_variable_dicts("captain", pairs, cat=pulp.LpBinary)

    prob += pulp.lpSum(
        xp[p, gw] * (s[p, gw] + c[p, gw] + BENCH_WEIGHT * (x[p] - s[p, gw])) for p in ids for gw in gws
    )

    prob += pulp.lpSum(x[p] for p in ids) == 15
    for position, count in SQUAD_COUNTS.items():
        prob += pulp.lpSum(x[p] for p in ids if pool.at[p, "position"] == position) == count
    for club in pool["team_id"].unique():
        prob += pulp.lpSum(x[p] for p in ids if pool.at[p, "team_id"] == club) <= MAX_PER_CLUB
    # Budget: buying new players at their price, keeping squad players at their selling price.
    prob += pulp.lpSum(int(pool.at[p, "now_cost"]) * x[p] for p in new) + pulp.lpSum(
        sell[p] * x[p] for p in squad_ids
    ) <= bank + sum(sell.values())
    if n is not None:
        prob += pulp.lpSum(x[p] for p in new) == n
    for p in (keep & squad_ids) | (must_in & set(ids)):
        prob += x[p] == 1
    for previous in forbid:
        prob += pulp.lpSum(x[p] for p in previous if p in x) <= len(previous) - 1

    for gw in gws:
        prob += pulp.lpSum(s[p, gw] for p in ids) == 11
        prob += pulp.lpSum(c[p, gw] for p in ids) == 1
        for position, minimum in XI_MIN.items():
            starters = pulp.lpSum(s[p, gw] for p in ids if pool.at[p, "position"] == position)
            prob += starters >= minimum
            if position == "GKP":
                prob += starters == 1
        for p in ids:
            prob += s[p, gw] <= x[p]
            prob += c[p, gw] <= s[p, gw]

    stats = prob.solve(pulp.COIN_CMD(msg=False, timeLimit=TIME_LIMIT))
    if not stats.has_solution:
        return None

    chosen = {p for p in ids if x[p].varValue > 0.5}
    in_ids = tuple(sorted(chosen - squad_ids, key=lambda p: -pool.at[p, "now_cost"]))
    out_ids = tuple(sorted(squad_ids - chosen, key=lambda p: -sell[p]))
    value = sum(xp[p, gw] * (round(s[p, gw].varValue) + round(c[p, gw].varValue)) for p in ids for gw in gws)
    spent = sum(int(pool.at[p, "now_cost"]) for p in in_ids) - sum(sell[p] for p in out_ids)
    return Option(len(in_ids), out_ids, in_ids, value, 0, bank - spent)


def advise(
    players: pd.DataFrame,
    squad: pd.DataFrame,
    bank: int,
    free_transfers: int,
    gws: list[int],
    exclude_in: set[int] = frozenset(),
    keep: set[int] = frozenset(),
) -> list[Option]:
    """The best option for 0 up to free_transfers + 1 transfers (at least 2), sorted by score.

    The score is the xP gain minus the hit, plus what you win or lose in saved
    free transfers for next week, at FT_VALUE per transfer.
    """
    max_n = max(2, min(free_transfers + 1, MAX_FREE_TRANSFERS))
    options = [solve(players, squad, bank, gws, n, exclude_in, keep) for n in range(max_n + 1)]
    options = [o for o in options if o is not None]
    if not options:
        return []
    roll = next(o for o in options if o.n_transfers == 0)
    result = []
    for o in options:
        hit = HIT * max(0, o.n_transfers - free_transfers)
        gain = o.xp - roll.xp - hit
        ft_change = next_free_transfers(free_transfers, o.n_transfers) - next_free_transfers(free_transfers, 0)
        result.append(Option(o.n_transfers, o.out_ids, o.in_ids, o.xp, hit, o.bank_after, gain, gain + FT_VALUE * ft_change))
    return sorted(result, key=lambda o: -o.score)


def alternatives(
    players: pd.DataFrame,
    squad: pd.DataFrame,
    bank: int,
    gws: list[int],
    n: int = 1,
    k: int = 5,
    exclude_in: set[int] = frozenset(),
    keep: set[int] = frozenset(),
) -> list[Option]:
    """The k best different sets of n transfers, so you can choose yourself."""
    roll = solve(players, squad, bank, gws, 0, exclude_in, keep)
    found: list[Option] = []
    for _ in range(k):
        option = solve(players, squad, bank, gws, n, exclude_in, keep, [o.in_ids for o in found])
        if option is None:
            break
        found.append(Option(n, option.out_ids, option.in_ids, option.xp, 0, option.bank_after, option.xp - roll.xp))
    return found


@dataclass(frozen=True)
class BringIn:
    option: Option
    xp_without: float  # xP of the best squad with as many transfers but without the target


def bring_in(
    players: pd.DataFrame,
    squad: pd.DataFrame,
    bank: int,
    free_transfers: int,
    gws: list[int],
    target: int,
    max_hits: int = 1,
    keep: set[int] = frozenset(),
) -> list[BringIn]:
    """The best way to get target into the squad, for 1 up to free_transfers + max_hits transfers.

    Per number of transfers the best squad with target in it. The gain is the xP
    over gws minus the xP of the current squad without transfers, minus the hit.
    The score adds the change in saved free transfers, as in advise, so a second
    free transfer is only used when it adds more than FT_VALUE. Sorted by score.

    xp_without shows what the same number of transfers gives without the target,
    so you see what choosing him costs compared to the best transfers.
    """
    roll = solve(players, squad, bank, gws, 0, keep=keep)
    if roll is None:
        return []
    max_n = min(max(free_transfers, 1) + max_hits, len(squad))
    result = []
    for n in range(1, max_n + 1):
        option = solve(players, squad, bank, gws, n, keep=keep, must_in={target})
        if option is None:
            continue
        without = solve(players, squad, bank, gws, n, exclude_in={target}, keep=keep)
        hit = HIT * max(0, n - free_transfers)
        gain = option.xp - roll.xp - hit
        ft_change = next_free_transfers(free_transfers, n) - next_free_transfers(free_transfers, 0)
        scored = Option(n, option.out_ids, option.in_ids, option.xp, hit, option.bank_after, gain,
                        gain + FT_VALUE * ft_change)
        result.append(BringIn(scored, without.xp if without else option.xp))
    return sorted(result, key=lambda b: -b.option.score)
