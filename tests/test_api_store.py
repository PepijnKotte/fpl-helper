import httpx
import pytest

from fpl import api
from fpl.store import Store


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_updating_message_raises_unavailable():
    client = _client(lambda request: httpx.Response(200, json="The game is being updated."))
    with pytest.raises(api.FplUnavailable):
        api.bootstrap(client)


def test_unknown_team_raises_not_found():
    client = _client(lambda request: httpx.Response(404))
    with pytest.raises(api.FplNotFound):
        api.entry(1, client)


def test_store_returns_old_copy_when_fpl_is_unavailable(tmp_path):
    store = Store(tmp_path / "test.sqlite")
    store.put("bootstrap", {"ok": True}, fetched_at=0)

    def fail():
        raise api.FplUnavailable("The game is being updated.")

    cached = store.fetch("bootstrap", fail, max_age=60)
    assert cached.data == {"ok": True}
    assert cached.stale


def test_store_uses_fresh_copy_without_fetching(tmp_path):
    store = Store(tmp_path / "test.sqlite")
    store.put("bootstrap", {"ok": True})
    cached = store.fetch("bootstrap", lambda: pytest.fail("should not fetch"), max_age=60)
    assert cached.data == {"ok": True}
    assert not cached.stale
