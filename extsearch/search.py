"""Search across every marketplace at once, plus product cards.

This module knows nothing about MCP or HTTP: mcp_server.py, api.py and cli.py
call it. Failures are raised as ExtSearchError and turned into JSON or HTTP
status codes by the facades.
"""

from __future__ import annotations

import asyncio
import math
import re
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, Literal

from .config import to_usd
from .errors import ExtSearchError
from .marketplaces import REGISTRY, Marketplace, catalog, resolve
from .olx import _is_junk, _query_is_accessory
from .proxies import set_proxies

SortKey = Literal["relevance", "newest", "cheapest", "expensive",
                  "rating", "rating_asc", "reviews", "reviews_asc", "discount"]

SORTS = ("relevance", "newest", "cheapest", "expensive",
         "rating", "rating_asc", "reviews", "reviews_asc", "discount")

LOCAL_SORTS = ("rating", "rating_asc", "reviews", "reviews_asc", "discount")

# Words that appear in titles of every category: a boom arm "for a microphone"
# is not a microphone. Price sorting must not treat them as a match.
GENERIC_WORDS = {
    "для", "под", "про", "the", "and", "with", "for",
    "microphone", "мікрофон", "микрофон", "mic",
    "phone", "телефон", "смартфон", "камера", "camera",
    "навушники", "наушники", "headphones", "кабель", "cable",
}


def _core_tokens(query: str) -> list[str]:
    """Distinctive words of the query: long enough and not a category name."""
    words = re.findall(r"[0-9a-zа-яіїєґё]{4,}", (query or "").lower())
    return [word for word in words if word not in GENERIC_WORDS]


def _rank(rows: list[dict[str, Any]], sort: str) -> list[dict[str, Any]]:
    if sort == "newest":
        return list(rows)  # adapter order is authoritative; dates may be absent
    if sort == "cheapest":
        return sorted(rows, key=lambda r: (r.get("price_usd") is None, r.get("price_usd") or 0))
    if sort == "expensive":
        return sorted(rows, key=lambda r: (r.get("price_usd") is None, -(r.get("price_usd") or 0)))
    if sort == "rating":
        return sorted(rows, key=lambda r: (r.get("rating") is None,
                                           -(r.get("rating") or 0),
                                           -(r.get("reviews_count") or 0)))
    if sort == "rating_asc":
        return sorted(rows, key=lambda r: (r.get("rating") is None, r.get("rating") or 0))
    if sort == "reviews":
        return sorted(rows, key=lambda r: (r.get("reviews_count") is None,
                                           -(r.get("reviews_count") or 0)))
    if sort == "reviews_asc":
        return sorted(rows, key=lambda r: (r.get("reviews_count") is None,
                                           r.get("reviews_count") or 0))
    if sort == "discount":
        def cut(row: dict[str, Any]) -> float:
            price, old = row.get("price"), row.get("old_price")
            if not price or not old or old <= price:
                return -1.0
            return (old - price) / old
        return sorted(rows, key=lambda r: -cut(r))
    return sorted(rows, key=lambda r: (-(r.get("relevance") or 0),
                                       r.get("price_usd") is None,
                                       r.get("price_usd") or 0))


async def search(
    query: str,
    *,
    where: str = "all",
    limit: int = 10,
    page: int = 1,
    price_min: float | None = None,
    price_max: float | None = None,
    min_rating: float | None = None,
    sort: SortKey | str = "relevance",
    strict: bool = False,
    junk_filter: bool | None = None,
    include_urls: bool = True,
    details: int = 0,
    per_source_limit: int | None = None,
    free_only: bool = False,
    proxies: str | list[str] | None = None,
    timeout: float | None = None,
    deadline: float | None = 45.0,
    concurrency: int = 6,
    hydrate: bool = True,
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Find a product across the marketplaces of the selected countries.

    Args:
        query: search phrase.
        where: "all", "ua", "ua,ru", "olx,ozon", "all,-ru" — countries and/or
            marketplace names, "-" excludes.
        limit: how many items to return in total (1..50).
        page: page number, starting at 1.
        price_min / price_max: price bounds in the item currency.
        min_rating: drop items without a rating (or below it).
        sort: relevance | newest | cheapest | expensive | rating | rating_asc
            | reviews | reviews_asc | discount. Price sorting uses price_usd,
            so items from different countries are comparable.
        strict: drop items whose title has none of the query words.
        junk_filter: None (auto for price sorts) | True | False.
        include_urls: add the product URL to every item.
        details: fetch delivery/payment/reviews for the first N items.
        per_source_limit: how many items to request from each marketplace.
        free_only: OLX "give away for free" category (UA only).
        proxies: list of "TYPE://IP:PORT"; replaces the process proxy pool.
        timeout: per-marketplace timeout in seconds.
        deadline: overall search/detail budget in seconds; None disables it.
        concurrency: maximum active marketplace searches (1..20).
        hydrate: False keeps Rozetka results as references without card requests.
        progress: optional callback receiving events while sources finish:
            {"event": "start"|"source"|"done"|"error", ...}. Percent is
            done/total; found is the number of items collected so far.
    """
    if proxies is not None:
        try:
            set_proxies(proxies)
        except ValueError as exc:
            raise ExtSearchError("bad_argument", str(exc)) from None
    if not isinstance(query, str):
        raise ExtSearchError("bad_argument", "query must be a string")
    query = query.strip()
    if not query and not free_only:
        raise ExtSearchError("bad_argument", "query must not be empty")
    if sort not in SORTS:
        raise ExtSearchError("bad_argument", f"sort must be one of: {', '.join(SORTS)}")
    try:
        limit = max(1, min(int(limit), 50))
        per_source = max(1, min(int(per_source_limit or limit), 50))
        page = max(1, int(page))
        details = int(details)
    except (ValueError, TypeError, OverflowError):
        raise ExtSearchError("bad_argument", "limit, page and details must be integers") from None
    for name, value in (("price_min", price_min), ("price_max", price_max),
                         ("min_rating", min_rating), ("timeout", timeout), ("deadline", deadline)):
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                  or not math.isfinite(value) or value < 0):
            raise ExtSearchError("bad_argument", f"{name} must be a finite non-negative number")
    if price_min is not None and price_max is not None and price_min > price_max:
        raise ExtSearchError("bad_argument", "price_min must not exceed price_max")
    if min_rating is not None and min_rating > 5:
        raise ExtSearchError("bad_argument", "min_rating must be 0..5")
    if timeout == 0 or deadline == 0:
        raise ExtSearchError("bad_argument", "timeout and deadline must be positive")
    if type(concurrency) is not int or not 1 <= concurrency <= 20:
        raise ExtSearchError("bad_argument", "concurrency must be 1..20")
    if type(hydrate) is not bool:
        raise ExtSearchError("bad_argument", "hydrate must be a boolean")

    try:
        wanted, excluded, notes = resolve(where)
    except ValueError as exc:
        raise ExtSearchError("bad_argument", str(exc)) from None

    if free_only and "olx" not in wanted:
        raise ExtSearchError("bad_argument",
                             "free_only works with OLX only: add olx to where")

    if junk_filter is None and sort in ("cheapest", "expensive", "discount"):
        junk_filter = not _query_is_accessory(query)

    started_at = time.monotonic()
    total_sources = len(wanted)
    progress_state = {"done": 0, "found": 0}

    def emit(event: dict[str, Any]) -> None:
        if progress is None:
            return
        try:
            progress(event)
        except Exception:
            pass

    emit({"event": "start", "query": query, "sources": list(wanted),
          "total": total_sources, "percent": 0})

    def _report(mp: Marketplace, status: str, returned: int,
                error: str | None, source_started: float) -> None:
        progress_state["done"] += 1
        progress_state["found"] += returned
        emit({
            "event": "source",
            "source": mp.name,
            "country": mp.country,
            "status": status,
            "returned": returned,
            "found": progress_state["found"],
            "done": progress_state["done"],
            "total": total_sources,
            "percent": round(progress_state["done"] / max(total_sources, 1) * 100),
            "elapsed_ms": int((time.monotonic() - source_started) * 1000),
            **({"error": error} if error else {}),
        })

    async def run_source(
        mp: Marketplace,
    ) -> tuple[str, list[dict[str, Any]], dict[str, Any] | None, ExtSearchError | None]:
        source_started = time.monotonic()
        try:
            coro = mp.search(
                query, limit=per_source, page=page,
                price_min=price_min,
                price_max=price_max,
                sort=sort, strict=strict, include_urls=include_urls,
                free_only=free_only,
                hydrate=hydrate,
            )
            res = await asyncio.wait_for(coro, timeout) if timeout else await coro
        except asyncio.TimeoutError:
            err = ExtSearchError("timeout", f"{mp.name}: no answer within {timeout}s",
                                 source=mp.name, country=mp.country)
            _report(mp, "error", 0, "timeout", source_started)
            return mp.name, [], {"returned": 0, "error": "timeout", "hint": err.message}, err
        except ExtSearchError as exc:
            exc.source = exc.source or mp.name
            exc.country = exc.country or mp.country
            info: dict[str, Any] = {"returned": 0, "error": exc.code}
            if exc.hint:
                info["hint"] = exc.hint
            _report(mp, "error", 0, exc.code, source_started)
            return mp.name, [], info, exc
        except Exception as exc:
            err = ExtSearchError(type(exc).__name__, f"{mp.name}: {exc}",
                                 source=mp.name, country=mp.country)
            _report(mp, "error", 0, type(exc).__name__, source_started)
            return mp.name, [], {"returned": 0, "error": type(exc).__name__}, err

        items = []
        try:
            if not isinstance(res, dict) or not isinstance(res.get("items", []), list):
                raise ValueError("adapter result must have an items list")
            for row in res.get("items") or []:
                row = dict(row)
                row["source"] = mp.name
                row["country"] = mp.country
                row["id"] = f"{mp.name}:{row['id']}"
                price_usd = to_usd(row.get("price"), row.get("currency"))
                if price_usd is not None:
                    row["price_usd"] = price_usd
                items.append(row)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            err = ExtSearchError("bad_response", f"{mp.name}: invalid adapter result ({exc})",
                                 source=mp.name, country=mp.country)
            _report(mp, "error", 0, err.code, source_started)
            return mp.name, [], {"returned": 0, "error": err.code}, err
        info = {"returned": len(items), "total": res.get("total")}
        if res.get("notes"):
            info["notes"] = res["notes"]
        for key in ("partial", "unhydrated", "hydration_error", "pagination"):
            if key in res:
                info[key] = res[key]
        _report(mp, "partial" if res.get("partial") else "ok", len(items), None, source_started)
        return mp.name, items, info, None

    sem = asyncio.Semaphore(concurrency)

    async def run_one(mp: Marketplace):
        async with sem:
            source_started = time.monotonic()
            remaining = deadline - (source_started - started_at) if deadline is not None else None
            try:
                if remaining is not None and remaining <= 0:
                    raise asyncio.TimeoutError
                if remaining is None:
                    return await run_source(mp)
                return await asyncio.wait_for(run_source(mp), remaining)
            except asyncio.TimeoutError:
                err = ExtSearchError("timeout", f"{mp.name}: overall search deadline exceeded",
                                     source=mp.name, country=mp.country)
                _report(mp, "error", 0, err.code, source_started)
                return mp.name, [], {"returned": 0, "error": err.code}, err

    outcomes = await asyncio.gather(*(run_one(REGISTRY[name]) for name in wanted))

    by_source: dict[str, list[dict[str, Any]]] = {}
    sources: dict[str, Any] = {}
    failures: list[ExtSearchError] = []
    for name, items, info, err in outcomes:
        if info is not None:
            sources[name] = info
        if err is not None:
            failures.append(err)
        if items:
            by_source[name] = items
        if info and info.get("notes"):
            notes.extend(info["notes"])

    failed = [name for name, info in sources.items()
              if info.get("error") and not by_source.get(name)]
    if not by_source:
        # A single requested marketplace should report its own error (blocked,
        # rate_limited, ...) instead of a generic "no results".
        if len(wanted) == 1 and failures:
            emit({"event": "error", "error": failures[0].code,
                  "message": failures[0].message, "percent": 100})
            raise failures[0]
        emit({"event": "error", "error": "no_results", "percent": 100})
        raise ExtSearchError(
            "no_results",
            "No marketplace returned items. " + (
                "; ".join(f"{n}: {sources[n].get('error')}" for n in failed)
                or "empty result set"),
            hint="try another country (where=...) or add proxies",
            details={"sources": sources},
        )

    if min_rating is not None:
        before = sum(len(rows) for rows in by_source.values())
        for name in list(by_source):
            by_source[name] = [row for row in by_source[name]
                               if row.get("rating") is not None and row["rating"] >= min_rating]
            if not by_source[name]:
                by_source.pop(name)
        dropped = before - sum(len(rows) for rows in by_source.values())
        if dropped:
            notes.append(f"min_rating={min_rating}: dropped {dropped} items without a rating")

    for name in by_source:
        by_source[name] = _rank(by_source[name], sort)

    mixed = len(by_source) > 1
    currencies = {row.get("currency") for rows in by_source.values() for row in rows}
    if len(currencies) > 1:
        notes.append("mixed currencies (" + ", ".join(sorted(c for c in currencies if c)) +
                     "); prices are compared via the approximate price_usd")

    if mixed and sort in ("relevance", "newest"):
        merged: list[dict[str, Any]] = []
        queues = {name: list(by_source[name]) for name in wanted if name in by_source}
        while any(queues.values()):
            for name in list(queues):
                if queues[name]:
                    merged.append(queues[name].pop(0))
    elif sort in ("cheapest", "expensive"):
        merged = [row for name in wanted for row in by_source.get(name, [])]
        merged.sort(key=(lambda r: (r.get("price_usd") is None, r.get("price_usd") or 0))
                   if sort == "cheapest"
                   else (lambda r: (r.get("price_usd") is None, -(r.get("price_usd") or 0))))
    elif sort in LOCAL_SORTS:
        merged = [row for name in wanted for row in by_source.get(name, [])]
        merged = _rank(merged, sort)
    else:
        merged = [row for name in wanted for row in by_source.get(name, [])]

    if junk_filter:
        before = len(merged)
        merged = [row for row in merged if not _is_junk(row.get("title") or "")]
        if before != len(merged):
            notes.append(f"junk_filter: removed {before - len(merged)} accessories")

    # Price sorting looks at the number only, so anything that merely shares a
    # generic word with the query wins: a boom arm "for a microphone", a webcam
    # "with a microphone", a cosmetic sponge from a shop whose own search matched
    # something else. Keep rows that mention a distinctive query token (brand or
    # model); fall back to the plain relevance floor when the query has none.
    if sort in ("cheapest", "expensive", "discount"):
        core = _core_tokens(query)
        if core:
            kept = [row for row in merged
                    if any(token in (row.get("title") or "").lower() for token in core)]
            if kept:
                dropped = len(merged) - len(kept)
                if dropped:
                    notes.append(f"sort={sort}: dropped {dropped} rows without "
                                 f"{', '.join(core[:2])!r} in the title")
                merged = kept
        else:
            kept = [row for row in merged if (row.get("relevance") or 0) > 0]
            dropped = len(merged) - len(kept)
            if dropped:
                notes.append(f"sort={sort}: dropped {dropped} rows with no query word "
                             "in the title")
            merged = kept

    result: dict[str, Any] = {
        "query": query,
        "where": wanted,
        "excluded": excluded,
        "countries": sorted({REGISTRY[n].country for n in wanted}),
        "returned": min(len(merged), limit),
        "per_source_limit": per_source,
        "mixed": mixed,
        "sort": sort,
        "sources": sources,
        "items": merged[:limit],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    if any(info.get("partial") for info in sources.values()):
        result["partial"] = True

    if details and details > 0:
        remaining = deadline - (time.monotonic() - started_at) if deadline is not None else None
        try:
            if remaining is not None and remaining <= 0:
                raise asyncio.TimeoutError
            coro = _attach_details(result["items"], min(int(details), len(result["items"])))
            if remaining is None:
                await coro
            else:
                await asyncio.wait_for(coro, remaining)
        except asyncio.TimeoutError:
            notes.append("detail enrichment stopped at the overall search deadline")
        result["details_loaded"] = sum(
            1 for row in result["items"] if "delivery" in row or "payment" in row)
    if failed:
        notes.append("no answer: " + ", ".join(failed))
    if notes:
        result["notes"] = notes
    emit({"event": "done", "returned": result["returned"], "percent": 100,
          "total": total_sources, "found": progress_state["found"],
          "elapsed_ms": int((time.monotonic() - started_at) * 1000)})
    return result


async def select(item_id: str, max_description_chars: int = 600) -> dict[str, Any]:
    """Product card by an id from search results: "ozon:12345", "amazon:B0ABC…"."""
    raw = str(item_id).strip()
    source, _, offer_id = raw.partition(":")
    source = source.strip().lower()
    if not offer_id:
        source, offer_id = "olx", raw
    if source not in REGISTRY:
        raise ExtSearchError(
            "bad_argument",
            f"unknown source {source!r}. Available: {', '.join(sorted(REGISTRY))}",
        )
    mp = REGISTRY[source]
    if mp.get is None:
        raise ExtSearchError("unavailable",
                             f"{source} has no product-card parser, search only")
    try:
        data = await mp.get(offer_id.strip(), max_description_chars)
    except (ValueError, TypeError) as exc:
        raise ExtSearchError("bad_argument", f"invalid {source} item ID: {offer_id}") from exc
    data["source"] = source
    data["country"] = mp.country
    return data


async def _load_details(item_id: str, max_description_chars: int) -> dict[str, Any]:
    return await select(item_id, max_description_chars)


async def _attach_details(rows: list[dict[str, Any]], count: int) -> None:
    sem = asyncio.Semaphore(2)

    async def one(row: dict[str, Any]) -> None:
        if row.get("partial") and row.get("details_error"):
            return
        async with sem:
            try:
                data = await _load_details(row["id"], 200)
            except ExtSearchError as exc:
                row["details_error"] = exc.code
                return
            except Exception as exc:
                row["details_error"] = type(exc).__name__
                return
        for key in ("delivery", "payment", "reviews", "free_shipping_from"):
            if data.get(key):
                row[key] = data[key]
        if data.get("price") is not None and row.get("price") is None:
            row["price"] = data["price"]

    await asyncio.gather(*(one(row) for row in rows[:count]))


def sources_catalog() -> dict[str, Any]:
    """What is available: countries, marketplaces, verification status."""
    return catalog()
