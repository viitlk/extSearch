import asyncio
import importlib

import pytest

from extsearch import ExtSearchError, SavedSearches


def test_read_only_empty_store_does_not_create_files(tmp_path):
    path = tmp_path / "missing" / "saved.sqlite3"
    store = SavedSearches(path)
    assert store.list()["searches"] == []
    assert store.history("example")["observations"] == []
    assert not path.parent.exists()


def test_saved_query_lifecycle(tmp_path):
    store = SavedSearches(tmp_path / "saved.sqlite3")
    assert store.save("example", "repositories", "esp32")["saved"]
    assert store.list()["searches"][0]["query"] == "esp32"
    with pytest.raises(ExtSearchError, match="already exists"):
        store.save("example", "repositories", "another")
    assert store.delete("example")["deleted"]
    assert store.list()["searches"] == []


@pytest.mark.parametrize("options", [
    {"token": "secret"}, {"proxies": ["private"]},
    {"filters": {"Authorization": "secret"}}, {"where": "olx"},
])
def test_saved_discovery_rejects_unapproved_options(tmp_path, options):
    store = SavedSearches(tmp_path / "saved.sqlite3")
    with pytest.raises(ExtSearchError, match="bad_argument"):
        store.save("test", "repositories", "esp32", options)
    assert not store.path.exists()


def test_saved_run_records_only_observed_changes(tmp_path, monkeypatch):
    module = importlib.import_module("extsearch.saved")
    store = SavedSearches(tmp_path / "saved.sqlite3")
    store.save("parts", "repositories", "esp32")
    rows = [
        [{"id": "a", "price": 10, "currency": "USD"}, {"id": "b"}],
        [{"id": "a", "price": 8, "currency": "USD"}],
        [{"id": "a", "price": None, "currency": "USD"}],
    ]

    async def fake_search(*args, **kwargs):
        return {"items": rows.pop(0)}

    monkeypatch.setattr(module, "discovery_search", fake_search)
    first = asyncio.run(store.run("parts"))
    assert len(first["changes"]) == 2
    second = asyncio.run(store.run("parts"))
    assert second["changes"] == [{"id": "a", "change": "observed_price_change",
                                  "before": 10, "after": 8, "currency": "USD"}]
    third = asyncio.run(store.run("parts"))
    assert third["changes"] == []
    assert len(store.history("parts")["observations"]) == 3
    assert store.delete("parts")["deleted"]
    assert store.history("parts")["observations"] == []


def test_saved_history_is_bounded(tmp_path, monkeypatch):
    module = importlib.import_module("extsearch.saved")
    store = SavedSearches(tmp_path / "saved.sqlite3")
    store.save("test", "repositories", "esp32")

    async def fake_search(*args, **kwargs):
        return {"items": []}

    monkeypatch.setattr(module, "discovery_search", fake_search)

    async def check():
        for _ in range(22):
            await store.run("test")

    asyncio.run(check())
    assert len(store.history("test")["observations"]) == 20


def test_saved_http_and_cli_require_explicit_action(tmp_path, monkeypatch, capsys):
    from fastapi.testclient import TestClient

    from extsearch.api import app
    from extsearch.cli import run

    monkeypatch.setattr("extsearch.saved.HOME_DIR", tmp_path)
    assert run(["saved", "list"]) == 0
    assert not (tmp_path / "saved-searches.sqlite3").exists()
    assert run(["saved", "save", "demo", "--kind", "repositories", "--query", "esp32"]) == 0
    with TestClient(app) as client:
        response = client.post("/saved/list", json={})
        assert response.status_code == 200
        assert response.json()["searches"][0]["name"] == "demo"
        assert client.post("/saved/delete", json={"name": "demo"}).status_code == 200


def test_saved_dispatch_errors_are_structured(monkeypatch, tmp_path):
    from extsearch.saved import saved_search

    monkeypatch.setattr("extsearch.saved.HOME_DIR", tmp_path)
    with pytest.raises(ExtSearchError):
        asyncio.run(saved_search("run", "missing"))
    with pytest.raises(ExtSearchError):
        asyncio.run(saved_search("save", name="../secret", kind="repositories", query="esp32"))
