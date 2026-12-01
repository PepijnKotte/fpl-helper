"""SQLite cache for FPL responses.

Every response is stored as JSON under a key, together with the time it was
fetched. When FPL is unavailable the last stored copy is used instead.
"""

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fpl.api import FplUnavailable


@dataclass(frozen=True)
class Cached:
    data: Any
    fetched_at: float
    stale: bool = False  # True when FPL was unavailable and an old copy is returned
    error: str | None = None


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS cache ("
                " key TEXT PRIMARY KEY,"
                " fetched_at REAL NOT NULL,"
                " body TEXT NOT NULL)"
            )

    def _connect(self) -> sqlite3.Connection:
        # A new connection per call: Streamlit serves pages from several threads.
        return sqlite3.connect(self.path)

    def get(self, key: str) -> Cached | None:
        with self._connect() as conn:
            row = conn.execute("SELECT body, fetched_at FROM cache WHERE key = ?", (key,)).fetchone()
        if row is None:
            return None
        return Cached(json.loads(row[0]), row[1])

    def put(self, key: str, data: Any, fetched_at: float | None = None) -> Cached:
        fetched_at = fetched_at if fetched_at is not None else time.time()
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO cache (key, fetched_at, body) VALUES (?, ?, ?)",
                (key, fetched_at, json.dumps(data)),
            )
        return Cached(data, fetched_at)

    def fetch(self, key: str, fetcher: Callable[[], Any], max_age: float, force: bool = False) -> Cached:
        """Return the stored copy if it is younger than max_age seconds, otherwise fetch.

        If fetching fails because FPL is unavailable, the stored copy is returned
        with stale=True. Without a stored copy the error is raised.
        """
        cached = self.get(key)
        if cached and not force and time.time() - cached.fetched_at < max_age:
            return cached
        try:
            return self.put(key, fetcher())
        except FplUnavailable as exc:
            if cached is None:
                raise
            return Cached(cached.data, cached.fetched_at, stale=True, error=str(exc))
