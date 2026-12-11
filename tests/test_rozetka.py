import asyncio

import pytest

from extsearch import ExtSearchError, resolve, rozetka_call
from extsearch.rozetka import RozetkaClient, search_products


def test_rozetka_in_country_search():
    assert "rozetka" in resolve("ua")[0]


def test_dispatch_rejects_unknown_operations():
    with pytest.raises(ExtSearchError, match="operation must"):
        asyncio.run(rozetka_call("_get", {"url": "https://example.com"}))


def test_dispatch_rejects_missing_arguments():
    with pytest.raises(ExtSearchError, match="product_id"):
        asyncio.run(rozetka_call("get_product"))


def test_batch_validation():
    for ids in ([], [0], [True], list(range(1, 62))):
        with pytest.raises(ExtSearchError):
            asyncio.run(RozetkaClient().get_products(ids))


def test_search_hydrates_and_preserves_order(monkeypatch):
    async def fake_get(self, url, params=None, **kwargs):
        if "search/api" in url:
            return {"goods": [{"id": 2}, {"id": 1}, {"id": 2}],
                    "quantities": {"goods_quantity_total_found": 40}}
        return [{"id": 1, "title": "Fifine one", "price": 100, "comments_mark": "4.5"},
                {"id": 2, "title": "Fifine two", "price": 200}]

    monkeypatch.setattr(RozetkaClient, "_get", fake_get)
    result = asyncio.run(search_products("Fifine", limit=10, include_urls=True))
    assert [p["id"] for p in result["items"]] == [2, 1]
    assert result["total"] == 40
    assert all(p["url"] for p in result["items"])
    assert result["items"][1]["rating"] == 4.5


def test_batch_serialization_and_error_envelope(monkeypatch):
    import extsearch.rozetka as module

    async def fake_fetch(url, params, **kwargs):
        assert params["ids"] == "1,2"
        return {"data": [], "errors": []}

    monkeypatch.setattr(module, "fetch_json", fake_fetch)
    assert asyncio.run(RozetkaClient().get_products([1, 2])) == []


def test_external_catalog_url_rejected():
    with pytest.raises(ExtSearchError):
        asyncio.run(RozetkaClient().browse_url("https://example.com/catalog"))


def test_http_dispatch():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from extsearch.api import app
    with TestClient(app) as client:
        assert "get_products" in client.get("/rozetka/operations").json()["operations"]
        assert client.post("/rozetka/unknown", json={}).status_code == 400


@pytest.fixture
def blocked_cards(monkeypatch):
    calls = []

    async def fake_get(self, url, params=None, **kwargs):
        calls.append((url, params))
        if "search/api" in url:
            return {"goods": [{"id": 2}, {"id": 1}, {"id": 2}],
                    "quantities": {"goods_quantity_total_found": 614},
                    "pagination": {"shown_page": params["page"], "total_pages": 11}}
        raise ExtSearchError("blocked", "Cloudflare challenge", source="rozetka")

    monkeypatch.setattr(RozetkaClient, "_get", fake_get)
    return calls


def test_blocked_hydration_keeps_references(blocked_cards):
    result = asyncio.run(search_products("esp32", page=2))
    assert result["partial"] is True
    assert result["total"] == 614
    assert result["pagination"]["shown_page"] == 2
    assert result["hydration_error"]["error"] == "blocked"
    assert [p["id"] for p in result["items"]] == [2, 1]
    assert all(p["price"] is None and p["title"] == "" and p["rating"] is None
               and p["url"].startswith("https://rozetka.com.ua/") for p in result["items"])
    assert len(blocked_cards) == 2


def test_blocked_hydration_respects_filters_and_url_hiding(blocked_cards):
    result = asyncio.run(search_products("esp32", include_urls=False, limit=1))
    assert result["returned"] == 1
    assert "url" not in result["items"][0]
    filtered = asyncio.run(search_products("esp32", price_min=10))
    assert filtered["returned"] == 0
    assert filtered["partial"] is True
    strict = asyncio.run(search_products("esp32", strict=True))
    assert strict["items"] == []


def test_orchestrator_propagates_partial_metadata(blocked_cards):
    from extsearch import search

    result = asyncio.run(search("esp32", where="rozetka", limit=2, details=2))
    assert result["returned"] == 2
    assert result["partial"] is True
    assert result["sources"]["rozetka"]["pagination"]["total_pages"] == 11
    assert result["sources"]["rozetka"]["hydration_error"]["error"] == "blocked"
    assert result["notes"]
    assert result["items"][0]["id"] == "rozetka:2"
    assert len(blocked_cards) == 2  # details must not retry failed hydration


def test_partial_http_search(blocked_cards):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from extsearch.api import app
    with TestClient(app) as client:
        response = client.get("/search", params={"q": "esp32", "where": "rozetka"})
    assert response.status_code == 200
    assert response.json()["partial"] is True


def test_partial_mcp_search(blocked_cards):
    pytest.importorskip("mcp")
    from extsearch.mcp_server import marketplace_search

    result = asyncio.run(marketplace_search("esp32", where="rozetka"))
    assert result["partial"] is True
    assert result["returned"] == 2


def test_partial_cli_search(blocked_cards, capsys):
    from extsearch.cli import run

    assert run(["search", "esp32", "--where", "rozetka"]) == 0
    output = capsys.readouterr().out
    assert "[ID only] rozetka:2" in output
    assert "IDs only" in output


def test_missing_batch_items_are_not_silently_lost(monkeypatch):
    async def fake_get(self, url, params=None, **kwargs):
        if "search/api" in url:
            return {"goods": [{"id": 2}, {"id": 1}]}
        return [{"id": 1, "title": "ESP32", "price": 100}]

    monkeypatch.setattr(RozetkaClient, "_get", fake_get)
    result = asyncio.run(search_products("esp32"))
    assert result["returned"] == 2
    assert result["unhydrated"] == 1
    reference = next(p for p in result["items"] if p.get("partial"))
    assert reference["details_error"] == "missing_details"


def test_malformed_hydration_not_hidden(monkeypatch):
    async def fake_get(self, url, params=None, **kwargs):
        if "search/api" in url:
            return {"goods": [{"id": 1}]}
        return {"unexpected": "schema"}

    monkeypatch.setattr(RozetkaClient, "_get", fake_get)
    with pytest.raises(ExtSearchError, match="bad_response"):
        asyncio.run(search_products("esp32"))


@pytest.mark.parametrize("item", [
    {"id": None}, {"id": True}, {"id": 1, "title": []},
    {"id": 1, "price": "not-a-price"}, {"id": 1, "comments_mark": "NaN"},
])
def test_invalid_product_data_is_structured_error(item):
    from extsearch.rozetka import normalize_product

    with pytest.raises(ExtSearchError) as caught:
        normalize_product(item)
    assert caught.value.code == "bad_response"


def test_card_does_not_return_wrong_product(monkeypatch):
    from extsearch.rozetka import get_product_card

    async def fake_products(self, ids):
        return [{"id": 2, "title": "Other product"}]

    monkeypatch.setattr(RozetkaClient, "get_products", fake_products)
    with pytest.raises(ExtSearchError, match="not_found"):
        asyncio.run(get_product_card(1))


def test_card_normalization_and_description_limit(monkeypatch):
    from extsearch.rozetka import get_product_card

    async def fake_products(self, ids):
        return [{"id": 1, "title": "ESP32", "price": "10", "docket": "Description text",
                 "comments_mark": 4.5, "comments_amount": 5}]

    monkeypatch.setattr(RozetkaClient, "get_products", fake_products)
    card = asyncio.run(get_product_card(1, 5))
    assert card["description"] == "Descr…"
    assert card["reviews"]["count"] == 5
    assert card["price"] == 10
