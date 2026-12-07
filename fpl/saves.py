"""Saved teams: a squad you build and keep, to see later how it would have scored.

A saved team has a fixed eleven, bench order, captain and vice-captain. From
the first gameweek after saving it scores like FPL would score it: the same
lineup and captain every gameweek, with automatic substitutions for starters
who did not play. Only finished gameweeks count.

The teams are stored as one JSON file, locally or in a private GitHub Gist.
The Gist keeps them when the online app restarts, because Streamlit Community
Cloud wipes the local files on every restart and deploy.
"""

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import httpx
import pandas as pd

FILENAME = "fpl-helper-saved-teams.json"
GIST_DESCRIPTION = "FPL-helper: opgeslagen teams"
GITHUB_API = "https://api.github.com"
TIMEOUT = 20.0
XI_MIN = {"GKP": 1, "DEF": 3, "MID": 2, "FWD": 1}


class SaveStoreError(Exception):
    """The saved teams cannot be read or written."""


@dataclass(frozen=True)
class SavedTeam:
    name: str
    team_id: int  # the FPL team it is compared with
    first_gw: int  # the first gameweek it scores in
    starters: list[int]
    bench: list[int]  # bench goalkeeper first, then outfield players in substitution order
    captain: int
    vice_captain: int
    bank: int  # tenths, what is left after building it
    transfers: int  # players changed compared with your squad at the time
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="minutes"))
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    @property
    def squad(self) -> list[int]:
        return self.starters + self.bench

    @classmethod
    def from_dict(cls, data: dict) -> "SavedTeam":
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


def _encode(teams: list[SavedTeam]) -> str:
    return json.dumps([asdict(t) for t in teams], indent=2, ensure_ascii=False)


def _decode(text: str) -> list[SavedTeam]:
    return [SavedTeam.from_dict(row) for row in json.loads(text or "[]")]


class LocalStore:
    """The saved teams in a JSON file on this computer."""

    label = "lokaal bestand"

    def __init__(self, path: Path):
        self.path = path

    def load(self) -> list[SavedTeam]:
        if not self.path.exists():
            return []
        return _decode(self.path.read_text(encoding="utf-8"))

    def save_all(self, teams: list[SavedTeam]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(_encode(teams), encoding="utf-8")


class GistStore:
    """The saved teams in a private GitHub Gist, found by its file name.

    The token needs only the gist permission. Without a gist_id the store looks
    for a gist of the token's owner with FILENAME in it, and creates one at the
    first save if there is none.
    """

    label = "GitHub Gist"

    def __init__(self, token: str, gist_id: str | None = None, client: httpx.Client | None = None):
        self.gist_id = gist_id
        self.client = client or httpx.Client(
            base_url=GITHUB_API,
            timeout=TIMEOUT,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )

    def _request(self, method: str, path: str, **kwargs) -> dict | list:
        try:
            response = self.client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise SaveStoreError(f"GitHub is niet bereikbaar: {exc}") from exc
        if response.status_code >= 400:
            raise SaveStoreError(f"GitHub gaf status {response.status_code} terug: {response.text[:200]}")
        return response.json()

    def _find(self) -> str | None:
        page = 1
        while True:
            gists = self._request("GET", "/gists", params={"per_page": 100, "page": page})
            for gist in gists:
                if FILENAME in gist["files"]:
                    return gist["id"]
            if len(gists) < 100:
                return None
            page += 1

    def load(self) -> list[SavedTeam]:
        self.gist_id = self.gist_id or self._find()
        if self.gist_id is None:
            return []
        gist = self._request("GET", f"/gists/{self.gist_id}")
        file = gist["files"].get(FILENAME)
        if file is None:
            return []
        content = file["content"]
        if file.get("truncated"):
            try:
                content = httpx.get(file["raw_url"], timeout=TIMEOUT).text
            except httpx.HTTPError as exc:
                raise SaveStoreError(f"GitHub is niet bereikbaar: {exc}") from exc
        return _decode(content)

    def save_all(self, teams: list[SavedTeam]) -> None:
        files = {FILENAME: {"content": _encode(teams)}}
        self.gist_id = self.gist_id or self._find()
        if self.gist_id is None:
            gist = self._request("POST", "/gists", json={"description": GIST_DESCRIPTION, "public": False, "files": files})
            self.gist_id = gist["id"]
        else:
            self._request("PATCH", f"/gists/{self.gist_id}", json={"files": files})


@dataclass(frozen=True)
class GameweekScore:
    gw: int
    points: int
    eleven: list[int]  # after automatic substitutions
    captain: int | None  # who got the double points, None if captain and vice did not play
    subs: list[tuple[int, int]]  # (out, in)


def _valid(eleven: list[int], positions: dict[int, str]) -> bool:
    counts = pd.Series([positions[p] for p in eleven]).value_counts()
    return all(counts.get(pos, 0) >= minimum for pos, minimum in XI_MIN.items())


def score_gameweek(team: SavedTeam, gw: int, live: dict, positions: dict[int, str]) -> GameweekScore:
    """The points of a saved team in one gameweek, with FPL's automatic substitutions.

    live is the response of /event/{gw}/live/. A player played if he has minutes.
    First the bench goalkeeper replaces the goalkeeper if he did not play. Then
    each outfield bench player who played, in bench order, replaces the first
    starter who did not play, as long as the formation stays valid. The captain
    scores double, or the vice-captain if the captain did not play.
    """
    stats = {e["id"]: e["stats"] for e in live["elements"]}

    def minutes(p: int) -> int:
        return stats.get(p, {}).get("minutes", 0)

    def points(p: int) -> int:
        return stats.get(p, {}).get("total_points", 0)

    eleven = list(team.starters)
    subs = []
    bench_keeper = [p for p in team.bench if positions[p] == "GKP"]
    keeper = next(p for p in eleven if positions[p] == "GKP")
    if minutes(keeper) == 0 and bench_keeper and minutes(bench_keeper[0]) > 0:
        eleven[eleven.index(keeper)] = bench_keeper[0]
        subs.append((keeper, bench_keeper[0]))

    for sub in [p for p in team.bench if positions[p] != "GKP"]:
        if minutes(sub) == 0:
            continue
        for i, starter in enumerate(eleven):
            if positions[starter] == "GKP" or minutes(starter) > 0:
                continue
            trial = eleven[:i] + [sub] + eleven[i + 1:]
            if _valid(trial, positions):
                eleven = trial
                subs.append((starter, sub))
                break

    captain = next((c for c in (team.captain, team.vice_captain) if c in eleven and minutes(c) > 0), None)
    total = sum(points(p) for p in eleven) + (points(captain) if captain else 0)
    return GameweekScore(gw, total, eleven, captain, subs)


def compare(team: SavedTeam, lives: dict[int, dict], history_rows: list[dict],
            positions: dict[int, str]) -> pd.DataFrame:
    """Per finished gameweek since saving: the points of the saved team and of your own team.

    Your own points are the gameweek points minus the hits, as FPL counts them in
    your total. The saved team has no hits, because it is never changed.
    """
    own = {row["event"]: row["points"] - row["event_transfers_cost"] for row in history_rows}
    rows = []
    for gw in sorted(g for g in lives if g >= team.first_gw):
        score = score_gameweek(team, gw, lives[gw], positions)
        rows.append({"gw": gw, "saved": score.points, "own": own.get(gw)})
    frame = pd.DataFrame(rows, columns=["gw", "saved", "own"])
    frame["difference"] = frame["saved"] - frame["own"]
    return frame
