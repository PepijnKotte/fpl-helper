"""Chip planning: what each chip is worth in each gameweek, and a proposal for when to use it.

The values assume you keep your current squad. That is not what happens (you
make transfers), but it shows which gameweeks stand out. Bench Boost and Free
Hit are worth most in double and blank gameweeks, which FPL often only
announces later in the season. Run the plan again every week.
"""

from dataclasses import dataclass

import pandas as pd
import pulp

from fpl import transfers as tr
from fpl.lineup import best_lineup
from fpl.team import CHIP_LABELS

PLANNED = ("3xc", "bboost", "freehit")  # the wildcard is advised separately


def gameweek_overview(bootstrap: dict, fixtures: list[dict], events: list[int]) -> pd.DataFrame:
    """Per gameweek: the number of matches and which teams have a blank or a double."""
    names = {t["id"]: t["short_name"] for t in bootstrap["teams"]}
    count: dict[tuple[int, int], int] = {}
    for fx in fixtures:
        if fx["event"] in events:
            for team in (fx["team_h"], fx["team_a"]):
                count[(fx["event"], team)] = count.get((fx["event"], team), 0) + 1
    rows = []
    for gw in events:
        rows.append(
            {
                "gw": gw,
                "matches": sum(count.get((gw, t), 0) for t in names) // 2,
                "blank": ", ".join(names[t] for t in names if count.get((gw, t), 0) == 0),
                "double": ", ".join(names[t] for t in names if count.get((gw, t), 0) >= 2),
            }
        )
    return pd.DataFrame(rows)


def chip_values(players: pd.DataFrame, squad: pd.DataFrame, bank: int, gws: list[int], free_hit: bool = True) -> pd.DataFrame:
    """Per gameweek what Triple Captain, Bench Boost and Free Hit add to your current squad.

    - Triple Captain: the xP of your best captain once more.
    - Bench Boost: the xP of your four bench players.
    - Free Hit: the xP of the best possible team for that one gameweek (within
      your selling value plus bank) minus the xP of your own eleven and captain.
    """
    own = players[players["id"].isin(squad["id"])]
    rows = []
    for gw in gws:
        column = f"xp_{gw}"
        lineup = best_lineup(own, column)
        xp = own.set_index("id")[column]
        row = {
            "gw": gw,
            "base": lineup.xp,
            "3xc": float(xp[lineup.captain]),
            "3xc_player": lineup.captain,
            "bboost": float(xp[lineup.bench].sum()),
        }
        if free_hit:
            option = tr.solve(players, squad, bank, [gw], None)
            row["freehit"] = option.xp - lineup.xp if option else 0.0
        rows.append(row)
    return pd.DataFrame(rows)


@dataclass(frozen=True)
class ChipSlot:
    name: str
    start: int
    stop: int

    @property
    def label(self) -> str:
        return f"{CHIP_LABELS.get(self.name, self.name)} (GW{self.start}-{self.stop})"


def open_chips(chips: list[dict], chips_used: list[dict], next_event: int) -> list[ChipSlot]:
    """Chips that are not used yet and can still be played from next_event on."""
    result = []
    for chip in chips:
        used = any(u["name"] == chip["name"] and chip["start_event"] <= u["event"] <= chip["stop_event"] for u in chips_used)
        if not used and chip["stop_event"] >= next_event:
            result.append(ChipSlot(chip["name"], max(chip["start_event"], next_event), chip["stop_event"]))
    return sorted(result, key=lambda c: (c.start, c.name))


def plan(values: pd.DataFrame, slots: list[ChipSlot]) -> dict[ChipSlot, int]:
    """Give each chip the gameweek where it adds most, with at most one chip per gameweek (an FPL rule)."""
    slots = [s for s in slots if s.name in PLANNED and s.name in values.columns]
    value = values.set_index("gw")
    options = [(s, gw) for s in slots for gw in value.index if s.start <= gw <= s.stop]
    if not options:
        return {}
    prob = pulp.LpProblem("chips", pulp.LpMaximize)
    use = prob.add_variable_dicts("use", range(len(options)), cat=pulp.LpBinary)
    prob += pulp.lpSum(float(value.at[gw, s.name]) * use[i] for i, (s, gw) in enumerate(options))
    for slot in slots:
        prob += pulp.lpSum(use[i] for i, (s, _) in enumerate(options) if s == slot) <= 1
    for gw in value.index:
        prob += pulp.lpSum(use[i] for i, (_, g) in enumerate(options) if g == gw) <= 1
    stats = prob.solve(pulp.COIN_CMD(msg=False))
    if not stats.has_solution:
        return {}
    return {s: gw for i, (s, gw) in enumerate(options) if use[i].varValue > 0.5}
