from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from fpl.model import (
    Model,
    Scoring,
    _expected_half_goals,
    availability,
    fit,
    predict,
    return_date,
)


def test_return_date_from_news():
    assert return_date("Knee injury - Expected back 13 Dec", "2026-11-28T10:00:00Z") == datetime(
        2026, 12, 13, tzinfo=timezone.utc
    )
    # News in December about January is next year.
    assert return_date("Suspended until 03 Jan", "2026-12-20T10:00:00Z").year == 2027
    assert return_date("Hamstring injury - Unknown return date", None) is None


def test_expected_half_goals_matches_poisson():
    # For mu = 0 nothing is conceded, for large mu it approaches mu / 2 - 1/4.
    assert _expected_half_goals(np.array([0.0]))[0] == pytest.approx(0.0)
    assert _expected_half_goals(np.array([6.0]))[0] == pytest.approx(6.0 / 2 - 0.25, abs=0.01)


def _bootstrap(status, chance, news=""):
    return {
        "events": [
            {"id": 13, "deadline_time": "2026-12-01T18:30:00Z"},
            {"id": 14, "deadline_time": "2026-12-05T11:00:00Z"},
            {"id": 15, "deadline_time": "2026-12-14T11:00:00Z"},
        ],
        "elements": [{"id": 1, "status": status, "chance_of_playing_next_round": chance,
                      "news": news, "news_added": "2026-11-30T10:00:00Z"}],
    }


def test_availability_with_return_date():
    frame = availability(_bootstrap("i", 0, "Knee injury - Expected back 13 Dec"), [13, 14, 15])
    assert frame["factor"].tolist() == [0.0, 0.0, 1.0]


def test_availability_doubtful_recovers():
    frame = availability(_bootstrap("d", 50, "Knock - 50% chance of playing"), [13, 14, 15])
    assert frame["factor"].tolist() == [0.5, 0.75, 1.0]


def test_available_player_is_not_listed():
    assert availability(_bootstrap("a", None), [13, 14, 15]).empty


def _history():
    """Two teams that play each other: team 1 creates about 2.0 xG per match, team 2 about 0.5.

    Both create more at home, so the model finds a home advantage.
    """
    rows = []
    for gw in range(1, 9):
        home = gw % 2 == 1
        rows.append({"player_id": 10, "team_id": 1, "position": "FWD", "gw": gw, "n_fixtures": 1,
                     "opponent_id": 2, "home": home, "minutes": 90, "goals": 1, "assists": 0,
                     "xg": 2.4 if home else 1.6, "xa": 0.0, "xgc": 0.5, "saves": 0, "bonus": 1, "defcon": 0,
                     "yellow": 0, "total_points": 7})
        rows.append({"player_id": 20, "team_id": 2, "position": "DEF", "gw": gw, "n_fixtures": 1,
                     "opponent_id": 1, "home": not home, "minutes": 90, "goals": 0, "assists": 0,
                     "xg": 0.4 if home else 0.6, "xa": 0.0, "xgc": 2.0, "saves": 0, "bonus": 0, "defcon": 12,
                     "yellow": 0, "total_points": 3})
    frame = pd.DataFrame(rows)
    frame["opponent_id"] = frame["opponent_id"].astype("Int64")
    frame["home"] = frame["home"].astype("boolean")
    return frame


def test_fit_rates_strong_attack_and_weak_defence():
    model = fit(_history(), before_gw=9)
    assert model.attack[1] > 1 > model.attack[2]
    assert model.defence[2] > 1 > model.defence[1]
    # Always 90 minutes in his recent matches, times the chance he still misses a match without news.
    assert model.players.loc[10, "p60_recent"] == pytest.approx(1.0)
    assert model.players.loc[10, "p60"] == pytest.approx(0.92)


def test_predict_home_beats_away():
    model = fit(_history(), before_gw=9)
    upcoming = pd.DataFrame([
        {"player_id": 10, "team_id": 1, "gw": 9, "opponent_id": 2, "home": True},
        {"player_id": 10, "team_id": 1, "gw": 10, "opponent_id": 2, "home": False},
    ])
    xp = predict(model, upcoming).set_index("gw")["xp"]
    assert xp[9] > xp[10] > 0


def test_predict_double_gameweek_adds_both_matches():
    model = fit(_history(), before_gw=9)
    single = pd.DataFrame([{"player_id": 10, "team_id": 1, "gw": 9, "opponent_id": 2, "home": True}])
    away = single.assign(home=False)
    double = pd.concat([single, away])
    home_xp = predict(model, single)["xp"].iloc[0]
    away_xp = predict(model, away)["xp"].iloc[0]
    assert predict(model, double)["xp"].iloc[0] == pytest.approx(home_xp + away_xp)


def test_unavailable_player_scores_zero():
    model = fit(_history(), before_gw=9)
    upcoming = pd.DataFrame([{"player_id": 10, "team_id": 1, "gw": 9, "opponent_id": 2, "home": True}])
    out = pd.DataFrame([{"player_id": 10, "gw": 9, "factor": 0.0}])
    assert predict(model, upcoming, out)["xp"].iloc[0] == pytest.approx(0.0)


def test_scoring_from_bootstrap():
    scoring = Scoring.from_bootstrap({"game_config": {"scoring": {
        "short_play": 1, "long_play": 2, "goals_scored": {"GKP": 10, "DEF": 6, "MID": 5, "FWD": 4},
        "assists": 3, "clean_sheets": {"GKP": 4, "DEF": 4, "MID": 1, "FWD": 0},
        "goals_conceded": {"GKP": -1, "DEF": -1, "MID": 0, "FWD": 0}, "saves": 1,
        "defensive_contribution": {"GKP": 0, "DEF": 2, "MID": 2, "FWD": 2}, "yellow_cards": -1,
    }}})
    assert scoring.goals["GKP"] == 10
    assert scoring.defcon["DEF"] == 2


def _forwards(lucky_bonus: int):
    """Twelve forwards on team 1 whose bonus follows their xG, plus player 99 with little xG.

    Player 99 gets lucky_bonus bonus points in total, spread over the first matches.
    """
    rows = []
    for gw in range(1, 9):
        for i in range(12):
            xg = 0.1 * (i + 1)
            rows.append({"player_id": i, "team_id": 1, "position": "FWD", "gw": gw, "n_fixtures": 1,
                         "opponent_id": 2, "home": True, "minutes": 90, "goals": 0, "assists": 0, "xg": xg,
                         "xa": 0.0, "xgc": 1.0, "saves": 0, "bonus": round(xg * 2) if gw % 2 else 0,
                         "defcon": 0, "yellow": 0, "total_points": 2})
        rows.append({"player_id": 99, "team_id": 1, "position": "FWD", "gw": gw, "n_fixtures": 1,
                     "opponent_id": 2, "home": True, "minutes": 90, "goals": 0, "assists": 0, "xg": 0.1,
                     "xa": 0.0, "xgc": 1.0, "saves": 0, "bonus": 3 if gw <= lucky_bonus // 3 else 0,
                     "defcon": 0, "yellow": 0, "total_points": 2})
    frame = pd.DataFrame(rows)
    frame["opponent_id"] = frame["opponent_id"].astype("Int64")
    frame["home"] = frame["home"].astype("boolean")
    return frame


def test_lucky_bonus_is_pulled_towards_bonus_from_xg():
    players = fit(_forwards(lucky_bonus=12), before_gw=9).players
    lucky, average = players.loc[99, "bonus90"], players.loc[5, "bonus90"]
    raw = 12 / 8  # bonus per match he actually got
    # Most of his lucky bonus disappears, because players with his xG hardly get bonus.
    assert lucky < raw / 2
    # A player with more xG still gets more bonus than a player with little xG.
    assert players.loc[11, "bonus90"] > players.loc[0, "bonus90"]
    assert average > 0
