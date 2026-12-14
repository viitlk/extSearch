import asyncio
import importlib
import json

import pytest

from extsearch import ExtSearchError, discovery_search
from extsearch.public import Document

STAMP = "2026-12-11T00:00:00+00:00"


@pytest.fixture
def providers(monkeypatch):
    calls = []

    async def fake_request(url, params=None, **kwargs):
        calls.append((url, params, kwargs))
        if "/search/repositories" in url:
            value = {"items": [{"id": 1, "full_name": "test/esp32", "html_url": "https://github.com/test/esp32",
                                "description": "ESP32 library", "stargazers_count": 5, "license": None}],
                     "total_count": 1}
        elif "/search/issues" in url:
            value = {"items": [{"id": 2, "title": "ESP32 bug", "html_url": "https://github.com/test/repo/issues/2",
                                "body": "details", "state": "open", "user": {"login": "tester"}}], "total_count": 1}
        elif "stackexchange" in url:
            value = {"items": [{"question_id": 3, "title": "ESP32 question", "link": "https://stackoverflow.com/q/3",
                                "owner": {"display_name": "A &amp; B", "link": "https://stackoverflow.com/users/1"},
                                "accepted_answer_id": 4, "content_license": "CC BY-SA 4.0"}],
                     "quota_remaining": 299}
        elif "npmjs" in url:
            value = {"objects": [{"package": {"name": "esp32", "version": "1.0", "links": {
                "npm": "https://www.npmjs.com/package/esp32"}}}], "total": 1}
        elif "pypi.org" in url:
            value = {"info": {"name": "requests", "version": "2.0", "package_url": "https://pypi.org/project/requests/"}}
        elif "crossref" in url:
            value = {"message": {"items": [{"DOI": "10.123/test", "title": ["ESP32 research"],
                                           "URL": "https://doi.org/10.123/test", "author": [{"family": "Test"}]}],
                                 "total-results": 1}}
        else:
            value = "<rss><channel><item><title>ESP32 update</title><link>https://example.com/1</link></item></channel></rss>"
        return Document(value, STAMP, True)

    monkeypatch.setattr("extsearch.discovery.request", fake_request)
    monkeypatch.setenv("EXTSEARCH_FEEDS", '{"news":"https://example.com/feed"}')
    return calls


@pytest.mark.parametrize("kind", ["repositories", "issues", "questions", "packages", "papers", "feeds"])
def test_discovery_kinds(kind, providers):
    result = asyncio.run(discovery_search(kind, "ESP32"))
    assert result["returned"] == 1
    assert result["items"][0]["retrieved_at"] == STAMP
    assert result["items"][0]["url"].startswith("https://")
    assert result["items"][0]["type"] != "product"
    assert len(providers) == 1


def test_pypi_is_exact_lookup(providers):
    result = asyncio.run(discovery_search("packages", "requests", filters={"registry": "pypi"}))
    assert "Exact-name" in result["notes"][0]
    assert "/pypi/requests/json" in providers[0][0]


def test_github_does_not_borrow_existing_login(monkeypatch, providers):
    monkeypatch.delenv("EXTSEARCH_GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("GITHUB_TOKEN", "must-not-be-used")
    asyncio.run(discovery_search("repositories", "esp32"))
    assert providers[0][2]["headers"] == {}


def test_question_attribution(providers):
    result = asyncio.run(discovery_search("questions", "esp32", filters={"accepted": True}))
    assert result["items"][0]["author"]["name"] == "A & B"
    assert result["items"][0]["content_license"] == "CC BY-SA 4.0"
    assert providers[0][1]["accepted"] == "true"


@pytest.mark.parametrize(("kind", "query", "kwargs"), [
    ("all", "test", {}), ("repositories", "", {}), ("packages", "test", {"limit": 0}),
    ("papers", "test", {"filters": {"year_from": "2020"}}),
    ("issues", "test", {"filters": {"page": 5}}),
    ("repositories", "test", {"filters": {"token": "secret"}}),
    ("packages", "word two", {"filters": {"registry": "pypi"}}),
])
def test_bad_arguments_do_not_contact_provider(kind, query, kwargs, providers):
    with pytest.raises(ExtSearchError) as caught:
        asyncio.run(discovery_search(kind, query, **kwargs))
    assert caught.value.code == "bad_argument"
    assert not providers


def test_bad_schema_is_structured(monkeypatch):
    async def fake_request(*args, **kwargs):
        return Document({"unexpected": True}, STAMP)

    monkeypatch.setattr("extsearch.discovery.request", fake_request)
    with pytest.raises(ExtSearchError, match="bad_response"):
        asyncio.run(discovery_search("repositories", "test"))


@pytest.mark.parametrize("url", [
    "http://example.com/rss", "https://localhost/rss", "https://127.0.0.1/rss",
    "https://[::1]/rss", "https://user:pass@example.com/rss",
])
def test_feeds_reject_unsafe_configuration(url, monkeypatch):
    from extsearch.discovery import configured_feeds

    monkeypatch.setenv("EXTSEARCH_FEEDS", json.dumps({"news": url}))
    with pytest.raises(ExtSearchError):
        configured_feeds()


def test_feed_entities_rejected():
    from extsearch.discovery import parse_feed

    with pytest.raises(ExtSearchError):
        parse_feed('<!DOCTYPE feed [<!ENTITY test "abc">]><feed/>', "abc", "news", Document("", STAMP))


def test_atom_and_deduplication():
    from extsearch.discovery import parse_feed

    entry = ('<entry><title>ESP32</title><link href="https://example.com/1"/>'
             '<summary>News</summary></entry>')
    rows = parse_feed(f'<feed xmlns="http://www.w3.org/2005/Atom">{entry}{entry}</feed>',
                      "esp32", "news", Document("", STAMP))
    assert len(rows) == 1


def test_discovery_http_cli_and_mcp(providers, capsys):
    from fastapi.testclient import TestClient

    from extsearch.api import app
    from extsearch.cli import run
    from extsearch.mcp_server import repository_search

    with TestClient(app) as client:
        response = client.post("/discover/repositories", json={"query": "esp32"})
        assert response.status_code == 200
        assert response.json()["returned"] == 1
    assert run(["discover", "repositories", "esp32"]) == 0
    assert json.loads(capsys.readouterr().out)["returned"] == 1
    assert asyncio.run(repository_search("esp32"))["returned"] == 1


def test_components_require_explicit_credentials(monkeypatch):
    monkeypatch.delenv("EXTSEARCH_MOUSER_KEY", raising=False)
    with pytest.raises(ExtSearchError, match="unavailable"):
        asyncio.run(discovery_search("components", "esp32"))


def test_mouser_price_breaks_and_moq(monkeypatch):
    async def fake_request(*args, **kwargs):
        return Document({"SearchResults": {"NumberOfResult": 1, "Parts": [{
            "MouserPartNumber": "123-TEST", "ManufacturerPartNumber": "TEST", "Min": "10", "Mult": "10",
            "PriceBreaks": [{"Quantity": 10, "Price": "$1.25", "Currency": "USD"},
                            {"Quantity": 100, "Price": "$0.90", "Currency": "USD"}],
        }]}}, STAMP)

    monkeypatch.setenv("EXTSEARCH_MOUSER_KEY", "fake-key")
    monkeypatch.setattr("extsearch.components.request", fake_request)
    result = asyncio.run(discovery_search("components", "test", filters={"quantity": 100}))
    assert result["items"][0]["unit_price"] == 0.9
    assert result["items"][0]["minimum_order_quantity"] == "10"
    result = asyncio.run(discovery_search("components", "test", filters={"quantity": 1}))
    assert result["items"][0]["unit_price"] is None
    assert "fake-key" not in json.dumps(result)


def test_digikey_preserves_packaging_variants(monkeypatch):
    async def fake_request(*args, **kwargs):
        assert kwargs["headers"]["Authorization"] == "Bearer fake-token"
        return Document({"ProductsCount": 1, "Products": [{
            "ManufacturerProductNumber": "ESP32", "ProductVariations": [{
                "DigiKeyProductNumber": "CUT-TAPE", "MinimumOrderQuantity": 1,
                "StandardPricing": [{"BreakQuantity": 1, "UnitPrice": 2.5}],
            }, {"DigiKeyProductNumber": "REEL", "MinimumOrderQuantity": 1000,
                "StandardPricing": [{"BreakQuantity": 1000, "UnitPrice": 1.5}]}],
        }]}, STAMP)

    monkeypatch.setenv("EXTSEARCH_DIGIKEY_CLIENT_ID", "fake-id")
    monkeypatch.setenv("EXTSEARCH_DIGIKEY_ACCESS_TOKEN", "fake-token")
    monkeypatch.setattr("extsearch.components.request", fake_request)
    result = asyncio.run(discovery_search("components", "esp32", filters={"provider": "digikey"}))
    assert result["returned"] == 2
    assert result["items"][0]["unit_price"] == 2.5
    assert result["items"][1]["unit_price"] is None
    assert "fake-token" not in json.dumps(result)


def test_budget_keeps_completed_sources(monkeypatch):
    from extsearch import REGISTRY, search

    cancelled = []

    async def fast(*args, **kwargs):
        return {"items": [{"id": 1, "title": "test", "price": 1, "currency": "UAH"}]}

    async def slow(*args, **kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    monkeypatch.setattr(REGISTRY["olx"], "search", fast)
    monkeypatch.setattr(REGISTRY["prom"], "search", slow)
    result = asyncio.run(search("test", where="olx,prom", deadline=0.02))
    assert result["returned"] == 1
    assert result["sources"]["prom"]["error"] == "timeout"
    assert cancelled


def test_concurrency_limit(monkeypatch):
    from extsearch import REGISTRY, search

    state = {"active": 0, "max": 0}

    async def fake(*args, **kwargs):
        state["active"] += 1
        state["max"] = max(state["max"], state["active"])
        await asyncio.sleep(0)
        state["active"] -= 1
        return {"items": [{"id": 1, "title": "test", "price": 1, "currency": "UAH"}]}

    for name in ("olx", "prom", "rozetka"):
        monkeypatch.setattr(REGISTRY[name], "search", fake)
    asyncio.run(search("test", where="olx,prom,rozetka", concurrency=1))
    assert state["max"] == 1


def test_no_hydrate_never_requests_cards(monkeypatch):
    from extsearch import search
    from extsearch.rozetka import RozetkaClient

    async def fake_get(self, url, params=None, **kwargs):
        assert "search/api" in url
        return {"goods": [{"id": 1}]}

    monkeypatch.setattr(RozetkaClient, "_get", fake_get)
    result = asyncio.run(search("esp32", where="rozetka", hydrate=False, details=1))
    assert result["items"][0]["details_error"] == "not_requested"


def test_public_transport_cache_and_secret_redaction(monkeypatch):
    public = importlib.import_module("extsearch.public")
    calls = []

    class Response:
        status_code = 200
        headers = None
        content = b'{"items":[]}'

        def json(self):
            return {"items": []}

    class Session:
        def __init__(self, **kwargs):
            assert "impersonate" not in kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def request(self, *args, **kwargs):
            calls.append(kwargs)
            assert kwargs["allow_redirects"] is False
            return Response()

    async def no_throttle(*args):
        pass

    monkeypatch.setattr(public, "AsyncSession", Session)
    monkeypatch.setattr(public, "throttle", no_throttle)
    monkeypatch.setattr(public, "_cache", {})
    monkeypatch.setattr(public, "_cooldowns", {})

    async def check():
        first = await public.request("https://example.com/api", headers={"Authorization": "secret"})
        first.data["items"].append(1)
        second = await public.request("https://example.com/api", headers={"Authorization": "secret"})
        assert second.cached is True
        assert second.data["items"] == []

    asyncio.run(check())
    assert len(calls) == 1
    assert "secret" not in repr(public._cache)


@pytest.mark.parametrize(("status", "expected"), [
    (401, "blocked"), (403, "blocked"), (404, "not_found"),
    (429, "rate_limited"), (500, "server_error"), (302, "http_error"),
])
def test_public_refusals_are_not_retried(status, expected, monkeypatch):
    public = importlib.import_module("extsearch.public")
    calls = []

    class Response:
        status_code = status
        headers = None

    response = Response()
    response.headers = {"Retry-After": "60"}

    class Session:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def request(self, *args, **kwargs):
            calls.append(True)
            return response

    async def no_throttle(*args):
        pass

    monkeypatch.setattr(public, "AsyncSession", Session)
    monkeypatch.setattr(public, "throttle", no_throttle)
    monkeypatch.setattr(public, "_cooldowns", {})
    with pytest.raises(ExtSearchError) as caught:
        asyncio.run(public.request("https://example.com/refusal", ttl=0))
    assert caught.value.code == expected
    assert len(calls) == 1
    if status == 429:
        with pytest.raises(ExtSearchError, match="rate_limited"):
            asyncio.run(public.request("https://example.com/refusal", ttl=0))
        assert len(calls) == 1


def test_order_multiple_invalidates_price_tier():
    from extsearch.components import _tier

    assert _tier([{"quantity": 10, "unit_price": 1}], 15, 10, 10) is None
