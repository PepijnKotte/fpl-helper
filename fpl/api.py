"""Calls to the public FPL API.

All knowledge of FPL endpoints lives in this module, so a change on the FPL
side only needs a fix here.
"""

from typing import Any

import httpx

BASE_URL = "https://fantasy.premierleague.com/api"
TIMEOUT = 20.0
HEADERS = {"User-Agent": "Mozilla/5.0 (fpl-helper)"}


class FplUnavailable(Exception):
    """FPL cannot be reached or is updating (e.g. right after a deadline)."""


class FplNotFound(Exception):
    """The requested team, league or gameweek does not exist (yet)."""


def _get(path: str, client: httpx.Client | None = None) -> Any:
    own_client = client is None
    client = client or httpx.Client(headers=HEADERS, timeout=TIMEOUT, follow_redirects=True)
    try:
        response = client.get(f"{BASE_URL}{path}")
    except httpx.HTTPError as exc:
        raise FplUnavailable(f"FPL is niet bereikbaar: {exc}") from exc
    finally:
        if own_client:
            client.close()

    if response.status_code == 404:
        raise FplNotFound(path)
    if response.status_code >= 400:
        raise FplUnavailable(f"FPL gaf status {response.status_code} terug voor {path}")

    data = response.json()
    # During updates FPL answers 200 with a bare JSON string instead of data.
    if isinstance(data, str):
        raise FplUnavailable(data)
    return data


def bootstrap(client: httpx.Client | None = None) -> dict:
    return _get("/bootstrap-static/", client)


def fixtures(client: httpx.Client | None = None) -> list[dict]:
    return _get("/fixtures/", client)


def entry(team_id: int, client: httpx.Client | None = None) -> dict:
    return _get(f"/entry/{team_id}/", client)


def entry_history(team_id: int, client: httpx.Client | None = None) -> dict:
    return _get(f"/entry/{team_id}/history/", client)


def entry_transfers(team_id: int, client: httpx.Client | None = None) -> list[dict]:
    return _get(f"/entry/{team_id}/transfers/", client)


def entry_picks(team_id: int, event: int, client: httpx.Client | None = None) -> dict:
    return _get(f"/entry/{team_id}/event/{event}/picks/", client)


def event_live(event: int, client: httpx.Client | None = None) -> dict:
    return _get(f"/event/{event}/live/", client)


def league_standings(league_id: int, page: int = 1, client: httpx.Client | None = None) -> dict:
    return _get(f"/leagues-classic/{league_id}/standings/?page_standings={page}", client)
