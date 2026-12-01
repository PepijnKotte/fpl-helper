from fpl.fixtures import fixture_matrix, fixture_summary, fixtures_by_team, upcoming_events

BOOTSTRAP = {
    "teams": [
        {"id": 1, "name": "Arsenal", "short_name": "ARS"},
        {"id": 2, "name": "Chelsea", "short_name": "CHE"},
        {"id": 3, "name": "Liverpool", "short_name": "LIV"},
    ],
    "events": [
        {"id": 1, "is_current": True, "is_next": False},
        {"id": 2, "is_current": False, "is_next": True},
        {"id": 3, "is_current": False, "is_next": False},
    ],
}
FIXTURES = [
    {"event": 2, "kickoff_time": "2026-08-20T14:00:00Z", "team_h": 1, "team_a": 2, "team_h_difficulty": 3, "team_a_difficulty": 4},
    {"event": 3, "kickoff_time": "2026-08-27T14:00:00Z", "team_h": 3, "team_a": 1, "team_h_difficulty": 4, "team_a_difficulty": 5},
    {"event": 3, "kickoff_time": "2026-08-30T14:00:00Z", "team_h": 1, "team_a": 2, "team_h_difficulty": 2, "team_a_difficulty": 4},
    {"event": None, "kickoff_time": None, "team_h": 2, "team_a": 3, "team_h_difficulty": 3, "team_a_difficulty": 3},
]


def test_upcoming_events_start_at_next_and_stop_at_season_end():
    assert upcoming_events(BOOTSTRAP, 5) == [2, 3]


def test_double_and_blank_gameweeks():
    by_team = fixtures_by_team(BOOTSTRAP, FIXTURES, [2, 3])
    summary = fixture_summary(by_team)

    assert summary.loc[1, "next_fixtures"] == "CHE (H), LIV (A) + CHE (H)"
    assert summary.loc[1, "n_fixtures"] == 3
    assert summary.loc[3, "next_fixtures"] == "-, ARS (H)"
    assert summary.loc[3, "fdr_avg"] == 4.0

    labels, difficulty = fixture_matrix(BOOTSTRAP, by_team)
    assert labels.loc["Arsenal", "GW3"] == "LIV (A) + CHE (H)"
    assert difficulty.loc["Arsenal", "GW3"] == 3.5
    assert labels.loc["Liverpool", "GW2"] == "-"
