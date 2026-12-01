"""Player history per gameweek in one shape, from two sources.

- The current season comes from the FPL live endpoint (/event/{gw}/live/).
- Earlier seasons come from the CSV files in vaastav/Fantasy-Premier-League,
  which the backtest uses.

Both give a row per player per gameweek in which his team played. In a double
gameweek the stats of both matches are added up and the opponent is empty,
because the live endpoint does not split xG per match.
"""

from pathlib import Path

import httpx
import pandas as pd

POSITIONS = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
STAT_COLUMNS = [
    "minutes", "goals", "assists", "xg", "xa", "xgc", "saves",
    "bonus", "defcon", "yellow", "total_points",
]
COLUMNS = ["player_id", "team_id", "position", "gw", "n_fixtures", "opponent_id", "home", *STAT_COLUMNS]

VAASTAV_URL = "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/master/data/{season}/{file}"


def from_live(bootstrap: dict, fixtures: list[dict], lives: dict[int, dict]) -> pd.DataFrame:
    """Build the history of the current season from live data per finished gameweek."""
    team_of = {p["id"]: p["team"] for p in bootstrap["elements"]}
    position_of = {p["id"]: POSITIONS[p["element_type"]] for p in bootstrap["elements"]}

    # Per team and gameweek: the opponents and whether the team played at home.
    played: dict[tuple[int, int], list[tuple[int, bool]]] = {}
    for fx in fixtures:
        if fx["event"] is None:
            continue
        played.setdefault((fx["team_h"], fx["event"]), []).append((fx["team_a"], True))
        played.setdefault((fx["team_a"], fx["event"]), []).append((fx["team_h"], False))

    rows = []
    for gw, live in lives.items():
        for element in live["elements"]:
            pid = element["id"]
            if pid not in team_of:
                continue
            matches = played.get((team_of[pid], gw), [])
            if not matches:
                continue  # blank gameweek for this team
            s = element["stats"]
            rows.append(
                {
                    "player_id": pid,
                    "team_id": team_of[pid],
                    "position": position_of[pid],
                    "gw": gw,
                    "n_fixtures": len(matches),
                    "opponent_id": matches[0][0] if len(matches) == 1 else None,
                    "home": matches[0][1] if len(matches) == 1 else None,
                    "minutes": s["minutes"],
                    "goals": s["goals_scored"],
                    "assists": s["assists"],
                    "xg": float(s["expected_goals"]),
                    "xa": float(s["expected_assists"]),
                    "xgc": float(s["expected_goals_conceded"]),
                    "saves": s["saves"],
                    "bonus": s["bonus"],
                    "defcon": s.get("defensive_contribution", 0),
                    "yellow": s["yellow_cards"],
                    "total_points": s["total_points"],
                }
            )
    return _typed(pd.DataFrame(rows, columns=COLUMNS))


def download_season(season: str, target: Path) -> Path:
    """Download merged_gw.csv and teams.csv of a season once, and return the folder."""
    folder = target / season
    folder.mkdir(parents=True, exist_ok=True)
    for remote, local in (("gws/merged_gw.csv", "merged_gw.csv"), ("teams.csv", "teams.csv")):
        path = folder / local
        if not path.exists():
            response = httpx.get(VAASTAV_URL.format(season=season, file=remote), timeout=60, follow_redirects=True)
            response.raise_for_status()
            path.write_bytes(response.content)
    return folder


def from_vaastav(folder: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Read a season from vaastav.

    Returns the history, the matches (a row per player per match, as input for a
    prediction) and FPL's own xP per player per gameweek.
    """
    raw = pd.read_csv(folder / "merged_gw.csv")
    teams = pd.read_csv(folder / "teams.csv")
    team_id = dict(zip(teams["name"], teams["id"]))

    raw = raw.rename(columns={"element": "player_id", "GW": "gw", "goals_scored": "goals",
                              "expected_goals": "xg", "expected_assists": "xa",
                              "expected_goals_conceded": "xgc", "defensive_contribution": "defcon",
                              "yellow_cards": "yellow", "opponent_team": "opponent_id", "was_home": "home"})
    raw["team_id"] = raw["team"].map(team_id)
    raw["position"] = raw["position"].replace({"GK": "GKP"})

    keys = ["player_id", "gw"]
    grouped = raw.groupby(keys)
    history = grouped[STAT_COLUMNS].sum()
    first = grouped[["team_id", "position", "opponent_id", "home"]].first()
    history = history.join(first)
    history["n_fixtures"] = grouped.size()
    history["opponent_id"] = history["opponent_id"].astype("Int64")
    history["home"] = history["home"].astype("boolean")
    double = history["n_fixtures"] > 1
    history.loc[double, "opponent_id"] = pd.NA
    history.loc[double, "home"] = pd.NA
    history = history.reset_index()[COLUMNS]

    matches = raw[["player_id", "team_id", "gw", "opponent_id", "home"]].copy()
    fpl_xp = grouped["xP"].first().rename("fpl_xp").reset_index()
    return _typed(history), matches, fpl_xp


def _typed(frame: pd.DataFrame) -> pd.DataFrame:
    for column in ("xg", "xa", "xgc"):
        frame[column] = frame[column].astype(float)
    frame["opponent_id"] = frame["opponent_id"].astype("Int64")
    frame["home"] = frame["home"].astype("boolean")
    return frame
