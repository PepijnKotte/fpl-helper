"""Upcoming fixtures per team, with the FPL difficulty rating (FDR)."""

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Fixture:
    event: int
    opponent: str
    home: bool
    difficulty: int

    @property
    def label(self) -> str:
        return f"{self.opponent} ({'H' if self.home else 'A'})"


def next_event_id(bootstrap: dict) -> int | None:
    for event in bootstrap["events"]:
        if event["is_next"]:
            return event["id"]
    return None


def current_event_id(bootstrap: dict) -> int | None:
    for event in bootstrap["events"]:
        if event["is_current"]:
            return event["id"]
    return None


def upcoming_events(bootstrap: dict, horizon: int) -> list[int]:
    start = next_event_id(bootstrap)
    if start is None:
        return []
    last = max(event["id"] for event in bootstrap["events"])
    return list(range(start, min(start + horizon, last + 1)))


def fixtures_by_team(bootstrap: dict, fixtures: list[dict], events: list[int]) -> dict[int, dict[int, list[Fixture]]]:
    """Map team id -> event -> fixtures. A blank gameweek is an empty list, a double has two entries."""
    short = {team["id"]: team["short_name"] for team in bootstrap["teams"]}
    result = {team_id: {event: [] for event in events} for team_id in short}
    wanted = set(events)
    for fx in sorted(fixtures, key=lambda f: f["kickoff_time"] or ""):
        event = fx["event"]
        if event not in wanted:
            continue
        home, away = fx["team_h"], fx["team_a"]
        result[home][event].append(Fixture(event, short[away], True, fx["team_h_difficulty"]))
        result[away][event].append(Fixture(event, short[home], False, fx["team_a_difficulty"]))
    return result


def fixture_summary(by_team: dict[int, dict[int, list[Fixture]]]) -> pd.DataFrame:
    """Per team: the fixtures as one line of text, the number of matches and the average FDR."""
    rows = []
    for team_id, per_event in by_team.items():
        parts, difficulties = [], []
        for fixtures in per_event.values():
            parts.append(" + ".join(f.label for f in fixtures) if fixtures else "-")
            difficulties.extend(f.difficulty for f in fixtures)
        rows.append(
            {
                "team_id": team_id,
                "next_fixtures": ", ".join(parts),
                "n_fixtures": len(difficulties),
                "fdr_avg": round(sum(difficulties) / len(difficulties), 2) if difficulties else None,
            }
        )
    return pd.DataFrame(rows).set_index("team_id")


def fixture_matrix(bootstrap: dict, by_team: dict[int, dict[int, list[Fixture]]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Two frames with a row per team and a column per gameweek: the labels and the FDR for colouring.

    For a double gameweek the FDR is the average of both matches, for a blank it is empty.
    """
    names = {team["id"]: team["name"] for team in bootstrap["teams"]}
    labels, difficulty = {}, {}
    for team_id, per_event in by_team.items():
        name = names[team_id]
        labels[name] = {f"GW{e}": (" + ".join(f.label for f in fx) if fx else "-") for e, fx in per_event.items()}
        difficulty[name] = {
            f"GW{e}": (sum(f.difficulty for f in fx) / len(fx) if fx else None) for e, fx in per_event.items()
        }
    return pd.DataFrame.from_dict(labels, orient="index"), pd.DataFrame.from_dict(difficulty, orient="index")
