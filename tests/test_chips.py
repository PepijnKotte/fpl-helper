import pandas as pd
import pytest

from fpl import chips as ch
from fpl import transfers as tr

BOOTSTRAP = {"teams": [{"id": 1, "short_name": "ARS"}, {"id": 2, "short_name": "CHE"},
                       {"id": 3, "short_name": "LIV"}, {"id": 4, "short_name": "MCI"}]}


def test_gameweek_overview_finds_blanks_and_doubles():
    fixtures = [
        {"event": 20, "team_h": 1, "team_a": 2}, {"event": 20, "team_h": 3, "team_a": 4},
        {"event": 21, "team_h": 1, "team_a": 3}, {"event": 21, "team_h": 1, "team_a": 4},
    ]
    overview = ch.gameweek_overview(BOOTSTRAP, fixtures, [20, 21]).set_index("gw")
    assert overview.at[20, "blank"] == "" and overview.at[20, "double"] == ""
    assert overview.at[21, "blank"] == "CHE"
    assert overview.at[21, "double"] == "ARS"
    assert overview.at[21, "matches"] == 2


CHIPS = [
    {"name": "3xc", "start_event": 1, "stop_event": 19},
    {"name": "bboost", "start_event": 1, "stop_event": 19},
    {"name": "3xc", "start_event": 20, "stop_event": 38},
]


def test_open_chips_skips_used_and_starts_at_next_gameweek():
    slots = ch.open_chips(CHIPS, [{"name": "bboost", "event": 5}], next_event=14)
    assert [(s.name, s.start, s.stop) for s in slots] == [("3xc", 14, 19), ("3xc", 20, 38)]


def test_plan_puts_at_most_one_chip_in_a_gameweek():
    values = pd.DataFrame({"gw": [14, 15], "3xc": [9.0, 5.0], "bboost": [10.0, 4.0], "freehit": [0.0, 0.0]})
    slots = [ch.ChipSlot("3xc", 14, 15), ch.ChipSlot("bboost", 14, 15)]
    plan = ch.plan(values, slots)
    # Both are best in GW14, but only one fits: 10 + 5 beats 9 + 4.
    assert plan == {ch.ChipSlot("bboost", 14, 15): 14, ch.ChipSlot("3xc", 14, 15): 15}


def _setup():
    """Fifteen squad players at 2 xP, and one star midfielder outside the squad at 10 xP in GW15 only."""
    rows, pid = [], 1
    for position, count in tr.SQUAD_COUNTS.items():
        for _ in range(count):
            rows.append({"id": pid, "position": position, "element_type": 1, "team_id": pid,
                         "now_cost": 50, "xp_14": 2.0, "xp_15": 2.0})
            pid += 1
    rows.append({"id": 100, "position": "MID", "element_type": 3, "team_id": 16,
                 "now_cost": 50, "xp_14": 0.0, "xp_15": 10.0})
    players = pd.DataFrame(rows)
    squad = pd.DataFrame({"id": range(1, 16), "sell_cost": 50})
    return players, squad


def test_chip_values():
    players, squad = _setup()
    values = ch.chip_values(players, squad, bank=0, gws=[14, 15]).set_index("gw")
    assert values.at[14, "3xc"] == pytest.approx(2.0)
    assert values.at[14, "bboost"] == pytest.approx(8.0)  # four bench players at 2
    assert values.at[14, "freehit"] == pytest.approx(0.0)
    # In GW15 a Free Hit swaps a midfielder for the star, who is also captain: (10 - 2) * 2.
    assert values.at[15, "freehit"] == pytest.approx(16.0)
