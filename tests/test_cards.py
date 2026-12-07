import pandas as pd
import pytest

from fpl.cards import suspension_risk


def _fixtures(played: int, upcoming: int) -> list[dict]:
    """Club 1 against club 2, one match per gameweek."""
    return [
        {"team_h": 1, "team_a": 2, "event": gw, "finished": gw <= played, "kickoff_time": f"2026-01-{gw:02d}T15:00:00Z"}
        for gw in range(1, played + upcoming + 1)
    ]


def _bootstrap(*yellow_cards: int) -> dict:
    return {"elements": [{"id": i + 1, "team": 1, "yellow_cards": y} for i, y in enumerate(yellow_cards)]}


def _matches(per_match: float, players=(1, 2, 3)) -> pd.DataFrame:
    # pts_cards is minus the expected yellow cards when a yellow costs a point.
    return pd.DataFrame([{"player_id": p, "gw": 15, "pts_cards": -per_match} for p in players])


def test_one_card_away_gets_the_chance_of_at_least_one_more():
    risk = suspension_risk(_bootstrap(4), _fixtures(14, 10), _matches(0.2)).set_index("player_id")
    assert risk.at[1, "cards_needed"] == 1
    # Five matches left until match 19, so 1 - e^(-1.0).
    assert risk.at[1, "ban_risk"] == pytest.approx(0.632, abs=0.001)
    assert risk.at[1, "ban_deadline_gw"] == 19


def test_two_away_is_less_likely_and_three_away_is_not_listed():
    risk = suspension_risk(_bootstrap(4, 3, 2), _fixtures(14, 10), _matches(0.2)).set_index("player_id")
    assert risk.at[2, "cards_needed"] == 2
    assert risk.at[2, "ban_risk"] < risk.at[1, "ban_risk"]
    assert 3 not in risk.index


def test_no_risk_after_match_nineteen():
    risk = suspension_risk(_bootstrap(4), _fixtures(19, 5), _matches(0.2))
    assert risk.empty


def test_player_without_prediction_has_no_risk():
    risk = suspension_risk(_bootstrap(4), _fixtures(14, 10), _matches(0.2, players=(9,))).set_index("player_id")
    assert risk.at[1, "ban_risk"] == pytest.approx(0.0)
