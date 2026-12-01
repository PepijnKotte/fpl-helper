import numpy as np
import pandas as pd

from fpl import league as lg


def _pick(element, position, captain=False):
    return {"element": element, "position": position, "is_captain": captain}


def test_normalised_picks_drop_bench_boost_and_triple_captain():
    picks = [_pick(1, 1, captain=True), _pick(2, 11), _pick(3, 12)]
    assert lg.normalised_picks(picks) == ((1, 2), (2, 1), (3, 0))


def _manager(entry, total, picks):
    return lg.Manager(entry, f"Team {entry}", f"Manager {entry}", 0, 0, total, 0, picks, ())


def test_ownership_counts_rivals_only():
    managers = [
        _manager(1, 100, ((10, 2), (11, 1))),  # me
        _manager(2, 100, ((10, 2), (12, 0))),
        _manager(3, 100, ((10, 1), (12, 1))),
    ]
    owned = lg.ownership(managers, me=1).set_index("player_id")
    assert owned.at[10, "owners"] == 2 and owned.at[10, "captains"] == 1
    assert owned.at[10, "eo"] == 1.5  # (2 + 1) / 2 rivals
    assert owned.at[12, "starters"] == 1
    assert 11 not in owned.index


def test_team_points_uses_multipliers():
    samples = {1: np.array([2.0, 4.0]), 2: np.array([1.0, 1.0])}
    assert lg.team_points(samples, ((1, 2), (2, 1), (3, 1)), 2).tolist() == [5.0, 9.0]


def test_captain_options_and_differential_when_behind():
    # The rival leads by 8 and scores 6 * 2 + 2 = 14. Player 1 (shared) always scores 6,
    # player 2 (only mine) scores 9 half of the time. Captain 1 gives me at most 6 + 9 + 6 = 21,
    # captain 2 gives 6 + 9 + 9 = 24: only the differential captain can overtake.
    n = 1000
    samples = {1: np.full(n, 6.0), 2: np.where(np.arange(n) % 2 == 0, 9.0, 0.0), 3: np.full(n, 2.0)}
    managers = [_manager(1, 100, ()), _manager(2, 108, ((1, 2), (3, 1)))]
    options = lg.captain_options(samples, managers, me=1, starters=[1, 2], candidates=[1, 2], n=n).set_index("player_id")
    # Captaining the shared player 1 never closes the gap, the differential 2 does half the time.
    assert options.at[1, "p_up"] == 0.0
    assert options.at[2, "p_up"] == 0.5
    assert lg.recommend_captain(options, [1, 2]) == 2


def test_recommend_keeps_xp_pick_when_difference_is_noise():
    options = pd.DataFrame({"exp_position": [3.20, 3.19]}, index=[7, 8])
    assert lg.recommend_captain(options, [7, 8]) == 7
