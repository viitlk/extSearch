"""Bounded transport for documented APIs. No fingerprint emulation or retries."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

from curl_cffi.requests import AsyncSession

from .config import __version__
from .errors import ExtSearchError
from .net import throttle
from .proxies import for_request

MAX_BYTES = 2 * 1024 * 1024
_cache: dict[str, tuple[float, Any, str]] = {}
_cooldowns: dict[str, float] = {}


@dataclass
class Document:
    data: Any
    retrieved_at: str
    cached: bool = False


def retry_after(raw: str | None) -> float:
    try:
        seconds = float(raw or "30")
    except ValueError:
        try:
            seconds = (parsedate_to_datetime(raw) - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            seconds = 30
    if not 0 <= seconds <= 3600:
        seconds = 30
    return max(1, seconds)


def defer(host: str, raw_seconds: str | None) -> None:
    _cooldowns[host] = max(_cooldowns.get(host, 0), time.monotonic() + retry_after(raw_seconds))


async def request(url: str, params: dict[str, Any] | None = None, *,
                  headers: dict[str, str] | None = None, ttl: float = 120,
                  text: bool = False, body: dict[str, Any] | None = None,
                  min_interval: float = 0.4) -> Document:
    """Only internal adapters choose URLs; feed URLs come from trusted configuration."""
    host = urlsplit(url).hostname or ""
    # Hash the key: API credentials must never be stored in readable cache keys.
    key = hashlib.sha256(json.dumps([url, params, headers, body, text],
                                    sort_keys=True).encode()).hexdigest()
    now = time.monotonic()
    hit = _cache.get(key)
    if ttl and hit and hit[0] > now:
        return Document(copy.deepcopy(hit[1]), hit[2], True)
    if _cooldowns.get(host, 0) > now:
        raise ExtSearchError("rate_limited", f"{host}: request cooldown is active")
    await throttle(min_interval)
    if _cooldowns.get(host, 0) > time.monotonic():
        raise ExtSearchError("rate_limited", f"{host}: request cooldown is active")
    try:
        async with AsyncSession(timeout=10) as client:
            response = await client.request(
                "POST" if body is not None else "GET", url, params=params, json=body,
                headers={"User-Agent": f"extsearch/{__version__} (+https://github.com/viitlk/extSearch)",
                         "Accept": "application/xml, text/xml" if text else "application/json",
                         **(headers or {})},
                proxies=for_request(), allow_redirects=False,
            )
    except asyncio.CancelledError:
        raise
    except Exception:
        raise ExtSearchError("network", f"{host}: request failed; credentials omitted") from None
    status = response.status_code
    if status == 429 or (status == 403 and response.headers.get("x-ratelimit-remaining") == "0"):
        defer(host, response.headers.get("Retry-After"))
        raise ExtSearchError("rate_limited", f"{host}: quota exceeded")
    if status in (401, 403):
        raise ExtSearchError("blocked", f"{host}: access refused; no retries performed")
    if status == 404:
        raise ExtSearchError("not_found", f"{host}: resource not found")
    if not 200 <= status < 300:
        raise ExtSearchError("server_error" if status >= 500 else "http_error",
                             f"{host}: HTTP {status}")
    if len(response.content) > MAX_BYTES:
        raise ExtSearchError("bad_response", f"{host}: response exceeds size limit")
    try:
        value = response.text if text else response.json()
    except ValueError:
        raise ExtSearchError("bad_response", f"{host}: invalid JSON") from None
    stamp = datetime.now(timezone.utc).isoformat()
    if ttl:
        if len(_cache) >= 128:
            _cache.clear()
        _cache[key] = (time.monotonic() + ttl, copy.deepcopy(value), stamp)
    return Document(value, stamp)
