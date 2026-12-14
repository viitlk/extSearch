"""Small, synthetic fixtures: parser regression tests, not live verification."""

import asyncio
import importlib

import pytest
from bs4 import BeautifulSoup

from extsearch import ExtSearchError
from extsearch.details import enrich, extract_reviews
from extsearch.marketplaces import adapters
from extsearch.olx import _clean_text, _extract_price
from extsearch.web import _clean_ddg_href, extract_text


@pytest.mark.parametrize(("parser", "args", "html", "expected"), [
    ("amazon_search", ("com", "test"),
     '<div data-component-type="s-search-result" data-asin="ABC123">'
     '<h2><a href="/dp/ABC123">Test product</a></h2>'
     '<span class="a-price"><span class="a-offscreen">$29.99</span></span></div>', "ABC123"),
    ("ebay_search", ("ebay.com", "USD", "test"),
     '<li class="s-item"><a class="s-item__link" href="https://www.ebay.com/itm/123456789012">'
     '<span class="s-item__title">Test product</span></a><span class="s-item__price">$20</span></li>',
     "123456789012"),
    ("rakuten_search", ("test",),
     '<div class="searchresultitem" data-id="shop:123" data-track-price="1000">'
     '<h2><a href="https://item.rakuten.co.jp/shop/123/">Test product</a></h2></div>', "shop:123"),
])
def test_foreign_html_parsers(parser, args, html, expected, monkeypatch):
    async def fake_fetch(*args, **kwargs):
        return html

    monkeypatch.setattr(adapters, "fetch_text", fake_fetch)
    rows = asyncio.run(getattr(adapters, parser)(*args))
    assert len(rows) == 1
    assert str(rows[0]["id"]) == expected
    assert rows[0]["price"] > 0
    assert rows[0]["url"].startswith("https://")


def test_amazon_challenge_is_not_empty_results(monkeypatch):
    async def fake_fetch(*args, **kwargs):
        return '<script>window.gokuProps = {}</script>'

    monkeypatch.setattr(adapters, "fetch_text", fake_fetch)
    with pytest.raises(ExtSearchError, match="blocked"):
        asyncio.run(adapters.amazon_search("com", "test"))


def test_prom_parser(monkeypatch):
    catalog = importlib.import_module("extsearch.catalog")

    async def fake_fetch(*args, **kwargs):
        return ('<div><a data-qaid="product_link" href="/ua/m123456-test">'
                '<span data-qaid="product_name">Test product</span></a>'
                '<span data-qaid="product_price" data-qaprice="100">100 грн</span></div>')

    monkeypatch.setattr(catalog, "_fetch", fake_fetch)
    rows = asyncio.run(catalog.prom_search("test"))
    assert rows[0]["id"] == 123456
    assert rows[0]["price"] == 100


def test_bigl_parser(monkeypatch):
    module = importlib.import_module("extsearch.catalog_extra")

    async def fake_fetch(*args, **kwargs):
        return ('<div data-qaid="product-item-123456">'
                '<a data-qaid="product-name" href="/p123456-test">Test product</a>'
                '<span data-qaid="product-price">150 грн</span></div>')

    monkeypatch.setattr(module, "_fetch", fake_fetch)
    rows = asyncio.run(module.bigl_search("test"))
    assert rows[0]["id"] == 123456
    assert rows[0]["price"] == 150


def test_reviews_microdata():
    soup = BeautifulSoup(
        '<div itemprop="aggregateRating"><meta itemprop="ratingValue" content="4,5">'
        '<meta itemprop="reviewCount" content="12"></div>', "html.parser")
    result = extract_reviews(soup)
    assert result["rating"] == 4.5
    assert result["count"] == 12


def test_delivery_and_payment_extraction():
    result = enrich("Нова пошта 100 грн. Оплата карткою онлайн.")
    assert any(r["method"].startswith("Nova Poshta") and r["price"] == 100
               for r in result["delivery"])
    assert any(r["method"] == "card online" for r in result["payment"])


def test_olx_free_price_and_html_description():
    item = {"params": [{"key": "price", "value": {
        "value": 0, "currency": "UAH", "type": "free",
    }}]}
    assert _extract_price(item) == (0, "UAH", False, True)
    assert _clean_text("Hello<br>World &amp; test") == "Hello\nWorld & test"


def test_web_text_removes_navigation_and_scripts():
    result = extract_text("<title>Test</title><nav>Menu</nav><main>"
                          "<h1>Article</h1><script>secret()</script><p>Useful text</p></main>")
    assert result["title"] == "Test"
    assert result["text"] == "Article\nUseful text"
    assert _clean_ddg_href("//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com") == "https://example.com"


def test_media_interleaves_sources_and_isolates_failure(monkeypatch):
    media = importlib.import_module("extsearch.media")

    async def good(*args, **kwargs):
        return {"items": [{"id": "a", "title": "A"}], "total": 1}

    async def bad(*args, **kwargs):
        raise ExtSearchError("blocked", "test")

    monkeypatch.setattr(media._s, "modrinth_search", good)
    monkeypatch.setattr(media._s, "curseforge_search", bad)
    result = asyncio.run(media.mod_search("test"))
    assert result["items"][0]["id"] == "modrinth:a"
    assert result["sources"]["curseforge"]["error"] == "blocked"
