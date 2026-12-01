import pandas as pd
import pytest

from fpl import lineup as lu
from fpl.model import Scoring


def _squad(xp_by_position):
    rows, pid = [], 1
    for position, values in xp_by_position.items():
        for xp in values:
            rows.append({"id": pid, "position": position, "xp_next": xp})
            pid += 1
    return pd.DataFrame(rows)


def test_best_lineup_fills_minimums_then_best_rest():
    squad = _squad({
        "GKP": [4.0, 3.0],
        "DEF": [5.0, 1.0, 1.0, 1.0, 1.0],
        "MID": [6.0, 6.0, 6.0, 6.0, 6.0],
        "FWD": [7.0, 7.0, 7.0],
    })
    lineup = lu.best_lineup(squad)
    # Three defenders is the minimum, so 3-4-3 with the best midfielders and all forwards.
    assert lineup.formation == "3-4-3"
    assert len(lineup.starters) == 11
    assert lineup.bench[0] == 2  # the bench goalkeeper comes first
    assert lineup.captain in {13, 14, 15}  # the forwards
    assert lineup.xp == pytest.approx(4 + 5 + 1 + 1 + 6 * 4 + 7 * 3 + 7)


def test_best_lineup_respects_maximum_forwards_and_minimum_forward():
    squad = _squad({
        "GKP": [4.0, 3.0],
        "DEF": [5.0, 5.0, 5.0, 5.0, 5.0],
        "MID": [5.0, 5.0, 5.0, 5.0, 5.0],
        "FWD": [0.5, 0.2, 0.1],
    })
    assert lu.best_lineup(squad).formation in {"5-4-1", "4-5-1"}


def _match(**kwargs):
    row = {"player_id": 1, "position": "FWD", "p_any": 1.0, "p60": 1.0, "exp_goals": 0.5,
           "exp_assists": 0.2, "mu": 1.2, "defcon_rate": 0.0, "pts_saves": 0.0,
           "pts_bonus": 0.4, "pts_cards": -0.1}
    row.update(kwargs)
    return row


def test_simulated_mean_is_close_to_the_expectation():
    sim = lu.simulate(pd.DataFrame([_match()]), Scoring(), n=50_000).iloc[0]
    expected = 2 + 0.5 * 4 + 0.2 * 3 + 0.4 - 0.1
    assert sim["sim_mean"] == pytest.approx(expected, abs=0.1)
    assert 0 < sim["p_haul"] < 0.2
    assert 0.3 < sim["p_blank"] < 0.8


def test_player_who_does_not_play_always_blanks():
    sim = lu.simulate(pd.DataFrame([_match(p_any=0.0, p60=0.0)]), Scoring(), n=1000).iloc[0]
    assert sim["sim_mean"] == 0 and sim["p_blank"] == 1


def test_double_gameweek_adds_both_matches():
    single = lu.simulate(pd.DataFrame([_match()]), Scoring(), n=50_000).iloc[0]
    double = lu.simulate(pd.DataFrame([_match(), _match()]), Scoring(), n=50_000).iloc[0]
    assert double["sim_mean"] == pytest.approx(2 * single["sim_mean"], rel=0.05)
    assert double["p_haul"] > single["p_haul"]


def test_apply_transfers():
    assert lu.apply_transfers([1, 2, 3], (2,), (9,)) == [1, 3, 9]
