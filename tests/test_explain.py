import pandas as pd
import pytest

from fpl.explain import PARTS, explain
from fpl.model import Settings, fit, predict_matches
from tests.test_model import _history

BOOTSTRAP = {"teams": [{"id": 1, "short_name": "AAA"}, {"id": 2, "short_name": "BBB"}]}


def _explained(player_id: int = 10):
    model = fit(_history(), before_gw=9)
    upcoming = pd.DataFrame([
        {"player_id": player_id, "team_id": 1, "gw": 9, "opponent_id": 2, "home": True},
        {"player_id": player_id, "team_id": 1, "gw": 10, "opponent_id": 2, "home": False},
    ])
    predicted = predict_matches(model, upcoming)
    none = pd.DataFrame(columns=["player_id", "gw", "factor"])
    return explain(model, _history(), predicted, none, BOOTSTRAP, player_id), model


def test_parts_add_up_to_the_xp():
    ex, _ = _explained()
    assert (ex.matches[list(PARTS)].sum(axis=1) - ex.matches["xp"]).abs().max() == pytest.approx(0.0, abs=1e-9)


def test_rate_mixes_own_rate_and_prior_by_minutes():
    ex, model = _explained()
    xg = ex.rates["xg"]
    assert xg.own_share == pytest.approx(ex.weighted_minutes / (ex.weighted_minutes + Settings().player_prior_minutes))
    assert xg.own_share * xg.own + (1 - xg.own_share) * xg.prior == pytest.approx(xg.result)
    assert xg.result == pytest.approx(model.players.loc[10, "xg90"])


def test_recent_weights_sum_to_one_and_latest_counts_most():
    ex, _ = _explained()
    assert ex.recent["Gewicht"].sum() == pytest.approx(1.0)
    assert ex.recent["GW"].iloc[0] == 8
    assert ex.recent["Gewicht"].iloc[0] == ex.recent["Gewicht"].max()


def test_minutes_show_before_and_after_the_correction():
    ex, _ = _explained()
    assert ex.minutes["recent"] == pytest.approx(90.0)
    assert ex.minutes["exp_minutes"] == pytest.approx(90.0 * Settings().minutes_factor)


def test_unknown_player_has_no_explanation():
    model = fit(_history(), before_gw=9)
    assert explain(model, _history(), pd.DataFrame(columns=["player_id"]), pd.DataFrame(columns=["player_id", "gw", "factor"]),
                   BOOTSTRAP, 999) is None
