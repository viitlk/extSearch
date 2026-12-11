"""Deterministic contract checks; these do not live-verify external parsers."""

import asyncio
import importlib
import inspect

import pytest

from extsearch import REGISTRY, ExtSearchError, search
from extsearch.compare import _group
from extsearch.rozetka import OPERATIONS, RozetkaClient, normalize_product, rozetka_call


@pytest.mark.parametrize("kwargs", [
    {"query": None}, {"query": []}, {"limit": "bad"}, {"page": float("inf")},
    {"price_min": float("nan")}, {"price_min": -1}, {"min_rating": 6},
    {"price_min": 100, "price_max": 1}, {"timeout": 0}, {"timeout": -1},
])
def test_search_invalid_arguments(kwargs):
    with pytest.raises(ExtSearchError) as caught:
        asyncio.run(search(**{"query": "test", **kwargs}))
    assert caught.value.code == "bad_argument"


@pytest.mark.parametrize(("operation", "arguments"), [
    ("search", {"text": None}), ("search", {"text": []}),
    ("search", {"text": "esp32", "page": True}),
    ("search", {"text": "esp32", "price_min": "invalid"}),
    ("get_products", {"product_ids": "1,2"}),
    ("get_product", {"product_id": 1, "is_group": "false"}),
    ("get_seller_by_name", {"name": None}),
    ("list_reviews", {"product_id": 1, "limit": "10"}),
    ("browse_url", {"url": []}), ("get_city", {"city_id": []}),
])
def test_rozetka_bad_arguments_return_http_400(operation, arguments):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from extsearch.api import app
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(f"/rozetka/{operation}", json={"arguments": arguments})
    assert response.status_code == 400, response.text
    assert response.json()["detail"]["error"] == "bad_argument"


@pytest.mark.parametrize("operation", OPERATIONS)
def test_all_rozetka_operations_dispatch_and_serialize(operation, monkeypatch):
    module = importlib.import_module("extsearch.rozetka")
    requests = []

    async def fake_fetch(url, params, **kwargs):
        requests.append((url, params))
        assert params["country"] == "UA"
        assert params["lang"] == "ua"
        assert all(not isinstance(v, (list, tuple, bool)) for v in params.values())
        if "/categories/get" in url:
            return {"data": {"category": {"href": "https://rozetka.com.ua/ua/test/c1/"}}}
        return {"data": {}}

    monkeypatch.setattr(module, "fetch_json", fake_fetch)
    values = {"text": "esp32", "product_id": 1, "product_ids": [1, 2],
              "category_id": 1, "url": "https://rozetka.com.ua/ua/test/c1/",
              "seller_id": 5, "name": "rozetka",
              "city_id": "d2ab80d6-1c4e-4ff9-b789-092914d451c6"}
    signature = inspect.signature(getattr(RozetkaClient, operation))
    arguments = {name: values[name] for name, p in signature.parameters.items()
                 if name != "self" and p.default is inspect.Parameter.empty}
    asyncio.run(rozetka_call(operation, arguments))
    assert requests


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_all_registered_sources_orchestrate(name, monkeypatch):
    async def fake_search(query, **kwargs):
        return {"items": [{"id": 123, "title": "Test product", "price": 10,
                           "currency": "USD", "relevance": 1}], "total": 1}

    monkeypatch.setattr(REGISTRY[name], "search", fake_search)
    result = asyncio.run(search("Test", where=name, limit=1))
    assert result["items"][0]["id"] == f"{name}:123"
    assert result["items"][0]["source"] == name
    assert result["returned"] == 1


def test_newest_preserves_adapter_order(monkeypatch):
    async def fake_search(query, **kwargs):
        return {"items": [
            {"id": 1, "title": "new test", "price": 10, "currency": "USD", "relevance": 0.2},
            {"id": 2, "title": "old test", "price": 10, "currency": "USD", "relevance": 1},
        ]}

    monkeypatch.setattr(REGISTRY["rozetka"], "search", fake_search)
    result = asyncio.run(search("test", where="rozetka", sort="newest"))
    assert [r["id"] for r in result["items"]] == ["rozetka:1", "rozetka:2"]


def test_mixed_currency_savings_are_not_raw_subtraction():
    result = _group([
        {"title": "test", "price": 100, "price_usd": 100, "currency": "USD", "source": "a"},
        {"title": "test", "price": 4500, "price_usd": 108, "currency": "UAH", "source": "b"},
    ])
    assert result["best"]["currency"] == "USD"
    assert "savings" not in result
    assert result["savings_usd"] == 8


def test_zero_usd_price_is_not_treated_as_missing():
    result = _group([
        {"title": "test", "price": 10, "price_usd": 0, "currency": "UAH", "source": "a"},
        {"title": "test", "price": 1, "price_usd": 1, "currency": "USD", "source": "b"},
    ])
    assert result["best"]["source"] == "a"


def test_normalize_numeric_strings_and_missing_rating():
    row = normalize_product({"id": 1, "title": "test", "price": "123.45"})
    assert row["price"] == 123.45
    assert row["rating"] is None
    with pytest.raises(ExtSearchError, match="bad_response"):
        normalize_product({"id": 1, "price": "NaN"})


def test_unknown_rating_excluded_even_with_zero_floor(monkeypatch):
    async def fake_search(query, **kwargs):
        return {"items": [{"id": 1, "title": "test", "price": 10, "currency": "USD"}]}

    monkeypatch.setattr(REGISTRY["rozetka"], "search", fake_search)
    result = asyncio.run(search("test", where="rozetka", min_rating=0))
    assert result["items"] == []


def test_sse_contains_result_and_single_error(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    api = importlib.import_module("extsearch.api")

    async def fake_search(*args, **kwargs):
        kwargs["progress"]({"event": "start"})
        kwargs["progress"]({"event": "done", "returned": 1})
        return {"items": [{"id": "rozetka:1"}], "returned": 1}

    monkeypatch.setattr(api, "search", fake_search)
    with TestClient(api.app) as client:
        response = client.get("/search/stream", params={"q": "test"})
    assert response.status_code == 200
    assert '"event": "result"' in response.text
    assert '"rozetka:1"' in response.text


def test_sse_error_emitted_once(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    api = importlib.import_module("extsearch.api")

    async def fake_search(*args, **kwargs):
        kwargs["progress"]({"event": "error", "error": "blocked"})
        raise ExtSearchError("blocked", "test rejection")

    monkeypatch.setattr(api, "search", fake_search)
    with TestClient(api.app) as client:
        response = client.get("/search/stream", params={"q": "test"})
    assert response.text.count('"event": "error"') == 1
    assert "test rejection" in response.text


def test_sse_close_cancels_search(monkeypatch):
    api = pytest.importorskip("extsearch.api")

    async def run():
        cancelled = asyncio.Event()

        async def fake_search(*args, **kwargs):
            kwargs["progress"]({"event": "start"})
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        monkeypatch.setattr(api, "search", fake_search)
        response = await api.search_stream(q="test")
        iterator = response.body_iterator
        await anext(iterator)
        await iterator.aclose()
        assert cancelled.is_set()

    asyncio.run(run())


def test_malformed_source_does_not_abort_other_sources(monkeypatch):
    async def broken(*args, **kwargs):
        return {"items": [{"title": "missing id"}]}

    async def good(*args, **kwargs):
        return {"items": [{"id": 1, "title": "test", "price": 1, "currency": "UAH"}]}

    monkeypatch.setattr(REGISTRY["rozetka"], "search", broken)
    monkeypatch.setattr(REGISTRY["olx"], "search", good)
    result = asyncio.run(search("test", where="rozetka,olx"))
    assert result["returned"] == 1
    assert result["sources"]["rozetka"]["error"] == "bad_response"


def test_proxy_ipv6_and_percent_encoded_credentials():
    from extsearch import parse_proxies

    assert parse_proxies("http://[::1]:8080") == ["http://[::1]:8080"]
    proxy = "http://user:p%40ss@example.com:8080"
    assert parse_proxies(proxy) == [proxy]


def test_freelance_rejects_lookalike_domains(monkeypatch):
    sources = importlib.import_module("extsearch.sources")
    web = importlib.import_module("extsearch.web")

    async def fake_search(*args, **kwargs):
        return {"results": [{"domain": "notkwork.ru", "url": "https://notkwork.ru"}]}

    monkeypatch.setattr(web, "web_search", fake_search)
    with pytest.raises(ExtSearchError, match="no_results"):
        asyncio.run(sources.freelance_search("test", boards=["kwork"]))
