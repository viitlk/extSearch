import asyncio
import importlib

import pytest

from extsearch import ExtSearchError, resolve, select
from extsearch.catalog import _finish


def test_all_with_explicit_source_still_includes_all():
    assert set(resolve("all,rozetka")[0]) == set(resolve("all")[0])


def test_finish_counts_sliced_results_and_hides_urls():
    rows = [{"id": i, "title": "test", "price": 1, "relevance": 1,
             "url": "https://example.com"} for i in range(3)]
    result = _finish(rows, total=3, page=1, limit=1, price_min=None,
                     price_max=None, sort=None, strict=False, query="test",
                     source="test", include_urls=False)
    assert result["returned"] == len(result["items"]) == 1
    assert "url" not in result["items"][0]


def test_invalid_item_id_is_structured_error():
    with pytest.raises(ExtSearchError, match="bad_argument"):
        asyncio.run(select("olx:not-a-number"))


def test_fx_invalid_overrides_do_not_break_import(monkeypatch):
    from extsearch.config import _load_fx

    for raw in ('[]', 'null', '{"UAH":"invalid"}', '{"UAH":-1}', '{"UAH":"NaN"}'):
        monkeypatch.setenv("EXTSEARCH_FX", raw)
        assert _load_fx()["UAH"] > 0


def test_cache_separates_text_and_json(monkeypatch):
    net = importlib.import_module("extsearch.net")

    class Response:
        status_code = 200
        text = '{"ok":true}'

    class Session:
        async def get(self, *args, **kwargs):
            return Response()

    async def no_throttle():
        pass

    monkeypatch.setattr(net, "session", lambda profile: Session())
    monkeypatch.setattr(net, "throttle", no_throttle)
    monkeypatch.setattr(net, "_cache", {})

    async def run():
        assert isinstance(await net.fetch_text("https://example.com"), str)
        assert await net.fetch_json("https://example.com") == {"ok": True}

    asyncio.run(run())


def test_http_400_is_not_cached_as_success(monkeypatch):
    net = importlib.import_module("extsearch.net")

    class Session:
        async def get(self, *args, **kwargs):
            return type("Response", (), {"status_code": 400})()

    async def no_throttle():
        pass

    monkeypatch.setattr(net, "session", lambda profile: Session())
    monkeypatch.setattr(net, "throttle", no_throttle)
    with pytest.raises(ExtSearchError, match="http_error"):
        asyncio.run(net.fetch_json("https://example.com/error", ttl=0))


def test_cloudflare_challenge_is_not_retried(monkeypatch):
    net = importlib.import_module("extsearch.net")
    calls = []

    class Session:
        async def get(self, *args, **kwargs):
            calls.append(args)
            return type("Response", (), {
                "status_code": 403, "headers": {"cf-mitigated": "challenge"},
            })()

    async def no_throttle():
        pass

    monkeypatch.setattr(net, "session", lambda profile: Session())
    monkeypatch.setattr(net, "throttle", no_throttle)
    with pytest.raises(ExtSearchError) as caught:
        asyncio.run(net.fetch_json("https://example.com/challenge", ttl=0))
    assert len(calls) == 1
    assert caught.value.code == "blocked"
    assert caught.value.details["reason"] == "cloudflare_challenge"
