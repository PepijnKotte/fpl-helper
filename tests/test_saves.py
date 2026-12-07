import json

import httpx
import pytest

from fpl import saves as sv

# 1-2 GKP, 3-7 DEF, 8-12 MID, 13-15 FWD
POSITIONS = {1: "GKP", 2: "GKP", **{i: "DEF" for i in range(3, 8)}, **{i: "MID" for i in range(8, 13)},
             13: "FWD", 14: "FWD", 15: "FWD"}


def _team(**kwargs):
    base = {
        "name": "Test", "team_id": 1, "first_gw": 10,
        "starters": [1, 3, 4, 5, 8, 9, 10, 11, 12, 13, 14],  # 3-5-2
        "bench": [2, 6, 7, 15],
        "captain": 13, "vice_captain": 8, "bank": 0, "transfers": 0,
    }
    base.update(kwargs)
    return sv.SavedTeam(**base)


def _live(points=None, minutes=None):
    """Every player plays 90 minutes and scores 2, unless given otherwise. Without minutes he scores 0."""
    points, minutes = points or {}, minutes or {}
    return {"elements": [
        {"id": p, "stats": {"minutes": minutes.get(p, 90), "total_points": points.get(p, 2) if minutes.get(p, 90) else 0}}
        for p in POSITIONS
    ]}


def test_everyone_plays():
    score = sv.score_gameweek(_team(), 10, _live(points={13: 10}), POSITIONS)
    # Ten starters at 2, the captain at 10 counted twice.
    assert score.points == 10 * 2 + 2 * 10
    assert score.subs == [] and score.captain == 13


def test_bench_goalkeeper_comes_on():
    score = sv.score_gameweek(_team(), 10, _live(points={2: 6}, minutes={1: 0}), POSITIONS)
    assert score.subs == [(1, 2)]
    assert 2 in score.eleven and 1 not in score.eleven


def test_first_bench_player_who_played_comes_on():
    score = sv.score_gameweek(_team(), 10, _live(points={7: 5}, minutes={9: 0, 6: 0}), POSITIONS)
    # 6 did not play either, so 7 comes on for the midfielder.
    assert score.subs == [(9, 7)]


def test_substitution_keeps_the_formation_valid():
    # A 3-5-2 loses a defender: the forward on the bench may not come on, because only two defenders would be left.
    team = _team(bench=[2, 15, 6, 7])
    score = sv.score_gameweek(team, 10, _live(minutes={3: 0}), POSITIONS)
    assert score.subs == [(3, 6)]


def test_vice_captain_takes_over():
    score = sv.score_gameweek(_team(), 10, _live(points={8: 7}, minutes={13: 0, 15: 0, 6: 0, 7: 0}), POSITIONS)
    assert score.captain == 8
    # Nine starters at 2 plus the vice-captain at 7 counted twice, and the captain scores nothing.
    assert score.points == 9 * 2 + 2 * 7


def test_compare_subtracts_hits_from_your_own_team():
    lives = {9: _live(), 10: _live(), 11: _live()}
    history = [{"event": 10, "points": 30, "event_transfers_cost": 4}, {"event": 11, "points": 20, "event_transfers_cost": 0}]
    frame = sv.compare(_team(), lives, history, POSITIONS)
    assert frame["gw"].tolist() == [10, 11]
    assert frame["own"].tolist() == [26, 20]
    assert frame["difference"].tolist() == [24 - 26, 24 - 20]


def test_local_store_round_trip(tmp_path):
    store = sv.LocalStore(tmp_path / "saves.json")
    assert store.load() == []
    team = _team()
    store.save_all([team])
    assert store.load() == [team]


class FakeGitHub:
    """Enough of the Gist API for the store: list, get, create and update."""

    def __init__(self, gists=None):
        self.gists = gists or {}
        self.calls = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.method, request.url.path))
        if request.method == "GET" and request.url.path == "/gists":
            return httpx.Response(200, json=[{"id": gid, "files": {n: {} for n in files}} for gid, files in self.gists.items()])
        if request.method == "GET":
            gid = request.url.path.split("/")[-1]
            return httpx.Response(200, json={"id": gid, "files": {
                n: {"content": c, "truncated": False} for n, c in self.gists[gid].items()}})
        body = json.loads(request.content)
        files = {n: f["content"] for n, f in body["files"].items()}
        if request.method == "POST":
            assert body["public"] is False
            self.gists["new"] = files
            return httpx.Response(201, json={"id": "new"})
        gid = request.url.path.split("/")[-1]
        self.gists[gid].update(files)
        return httpx.Response(200, json={"id": gid})


def _store(fake):
    return sv.GistStore("token", client=httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(fake.handler)))


def test_gist_store_creates_a_private_gist_at_the_first_save():
    fake = FakeGitHub({"other": {"notes.md": "x"}})
    store = _store(fake)
    assert store.load() == []
    store.save_all([_team()])
    assert ("POST", "/gists") in fake.calls
    assert sv.FILENAME in fake.gists["new"]


def test_gist_store_finds_and_updates_the_existing_gist():
    fake = FakeGitHub({"abc": {sv.FILENAME: "[]"}})
    store = _store(fake)
    store.save_all([_team(name="Wildcard")])
    assert ("PATCH", "/gists/abc") in fake.calls
    assert [t.name for t in _store(fake).load()] == ["Wildcard"]


def test_gist_store_reports_errors():
    store = sv.GistStore("token", client=httpx.Client(
        base_url="https://api.github.com", transport=httpx.MockTransport(lambda r: httpx.Response(401, text="Bad credentials"))))
    with pytest.raises(sv.SaveStoreError):
        store.load()
