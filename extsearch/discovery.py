"""Developer, research and feed search via documented public APIs."""

from __future__ import annotations

import html
import inspect
import ipaddress
import json
import os
import re
from typing import Any, get_type_hints
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from .components import component_search
from .errors import ExtSearchError
from .public import Document, defer, request
from .rozetka import _matches_type


def _arguments(query: str, limit: int, page: int) -> tuple[str, int, int]:
    if not isinstance(query, str) or not query.strip() or len(query) > 1000:
        raise ExtSearchError("bad_argument", "query must contain 1..1000 characters")
    if type(limit) is not int or not 1 <= limit <= 50 or type(page) is not int or not 1 <= page <= 100:
        raise ExtSearchError("bad_argument", "limit must be 1..50 and page 1..100")
    return query.strip(), limit, page


def _text(value: Any, limit: int = 600) -> str:
    return BeautifulSoup(str(value or ""), "html.parser").get_text(" ", strip=True)[:limit]


def _url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme in ("http", "https") and parts.hostname and not parts.username and not parts.password:
            return value
    except ValueError:
        pass
    return None


def _row(doc: Document, kind: str, source: str, id_: Any,
         title: Any, url: Any, snippet: Any = "", **fields: Any) -> dict[str, Any]:
    return {"id": f"{source}:{id_}", "type": kind, "source": source,
            "title": _text(title, 500), "url": _url(url), "snippet": _text(snippet),
            "retrieved_at": doc.retrieved_at, **fields}


def _result(query: str, doc: Document, items: list[dict[str, Any]],
            *, total: int | None = None, notes: list[str] | None = None) -> dict[str, Any]:
    return {"query": query, "returned": len(items), "total": total, "items": items,
            "retrieved_at": doc.retrieved_at, "cached": doc.cached, "notes": notes or []}


def _github_headers() -> dict[str, str]:
    # Explicit opt-in only. Never borrow gh's login, GITHUB_TOKEN or git credentials.
    token = os.environ.get("EXTSEARCH_GITHUB_TOKEN")
    return {"Authorization": f"Bearer {token}"} if token else {}


async def repository_search(query: str, limit: int = 10, page: int = 1,
                             sort: str = "best-match") -> dict[str, Any]:
    query, limit, page = _arguments(query, limit, page)
    if sort not in ("best-match", "stars", "updated"):
        raise ExtSearchError("bad_argument", "sort must be best-match, stars or updated")
    doc = await request("https://api.github.com/search/repositories",
                        {"q": query, "per_page": limit, "page": page,
                         **({"sort": sort} if sort != "best-match" else {})},
                        headers=_github_headers())
    rows = [_row(doc, "repository", "github", p["id"], p["full_name"], p["html_url"],
                 p.get("description"), stars=p.get("stargazers_count"), language=p.get("language"),
                 archived=p.get("archived"), updated_at=p.get("updated_at"),
                 license=(p.get("license") or {}).get("spdx_id"))
            for p in doc.data["items"]]
    return _result(query, doc, rows, total=doc.data.get("total_count"),
                   notes=["GitHub search may return incomplete results."] if doc.data.get("incomplete_results") else [])


async def issue_search(query: str, limit: int = 10, page: int = 1,
                        state: str = "all") -> dict[str, Any]:
    query, limit, page = _arguments(query, limit, page)
    if state not in ("all", "open", "closed"):
        raise ExtSearchError("bad_argument", "state must be all, open or closed")
    q = f"{query} is:issue" + (f" is:{state}" if state != "all" else "")
    doc = await request("https://api.github.com/search/issues",
                        {"q": q, "per_page": limit, "page": page}, headers=_github_headers())
    rows = [_row(doc, "issue", "github", p["id"], p["title"], p["html_url"], p.get("body"),
                 state=p.get("state"), updated_at=p.get("updated_at"),
                 author=(p.get("user") or {}).get("login"),
                 labels=[v.get("name") for v in p.get("labels", [])])
            for p in doc.data["items"]]
    return _result(query, doc, rows, total=doc.data.get("total_count"))


async def qa_search(query: str, limit: int = 10, page: int = 1,
                     site: str = "stackoverflow", accepted: bool = False,
                     tagged: str | None = None) -> dict[str, Any]:
    query, limit, page = _arguments(query, limit, page)
    if not re.fullmatch(r"[a-z0-9.-]{1,80}", site):
        raise ExtSearchError("bad_argument", "invalid Stack Exchange site")
    params = {"q": query, "site": site, "pagesize": limit, "page": page,
              "sort": "relevance", "filter": "withbody"}
    if accepted:
        params["accepted"] = "true"
    if tagged:
        params["tagged"] = tagged
    if os.environ.get("EXTSEARCH_STACKEXCHANGE_KEY"):
        params["key"] = os.environ["EXTSEARCH_STACKEXCHANGE_KEY"]
    doc = await request("https://api.stackexchange.com/2.3/search/advanced", params)
    if doc.data.get("error_id"):
        raise ExtSearchError("bad_response", "Stack Exchange rejected the request")
    rows = [_row(doc, "question", f"stackexchange/{site}", p["question_id"], p["title"],
                 p["link"], p.get("body"), score=p.get("score"), tags=p.get("tags", []),
                 accepted_answer_id=p.get("accepted_answer_id"),
                 author={"name": html.unescape((p.get("owner") or {}).get("display_name", "")),
                         "url": _url((p.get("owner") or {}).get("link"))},
                 content_license=p.get("content_license"))
            for p in doc.data["items"]]
    notes = ["Question excerpts require attribution and compliance with the content license."]
    result = _result(query, doc, rows, notes=notes)
    result.update(has_more=doc.data.get("has_more"), quota_remaining=doc.data.get("quota_remaining"))
    if doc.data.get("backoff"):
        # Successful responses can also ask clients to stop making requests.
        defer("api.stackexchange.com", str(doc.data["backoff"]))
    return result


async def package_search(query: str, limit: int = 10, page: int = 1,
                          registry: str = "npm") -> dict[str, Any]:
    query, limit, page = _arguments(query, limit, page)
    if registry == "npm":
        doc = await request("https://registry.npmjs.org/-/v1/search",
                            {"text": query, "size": limit, "from": (page - 1) * limit})
        rows = []
        for entry in doc.data["objects"]:
            p = entry["package"]
            rows.append(_row(doc, "package", "npm", p["name"], p["name"],
                             (p.get("links") or {}).get("npm"), p.get("description"),
                             version=p.get("version"), updated_at=p.get("date"),
                             keywords=p.get("keywords", [])))
        return _result(query, doc, rows, total=doc.data.get("total"))
    if registry == "pypi":
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}", query):
            raise ExtSearchError("bad_argument", "PyPI lookup requires an exact project name")
        doc = await request(f"https://pypi.org/pypi/{quote(query, safe='')}/json")
        p = doc.data["info"]
        row = _row(doc, "package", "pypi", p["name"], p["name"], p.get("package_url"),
                   p.get("summary"), version=p.get("version"),
                   requires_python=p.get("requires_python"),
                   license=p.get("license_expression") or p.get("license"))
        return _result(query, doc, [row] if page == 1 else [], total=1,
                       notes=["Exact-name lookup, not full-text PyPI search."])
    raise ExtSearchError("bad_argument", "registry must be npm or pypi")


async def paper_search(query: str, limit: int = 10, page: int = 1,
                        year_from: int | None = None) -> dict[str, Any]:
    query, limit, page = _arguments(query, limit, page)
    params = {"query.bibliographic": query, "rows": limit, "offset": (page - 1) * limit}
    if year_from is not None:
        if type(year_from) is not int or not 1000 <= year_from <= 2100:
            raise ExtSearchError("bad_argument", "year_from must be 1000..2100")
        params["filter"] = f"from-pub-date:{year_from}-01-01"
    doc = await request("https://api.crossref.org/works", params)
    data = doc.data["message"]
    rows = [_row(doc, "paper", "crossref", p["DOI"], " ".join(p.get("title", [])),
                 p.get("URL"), p.get("abstract"),
                 doi=p["DOI"], authors=[{"given": a.get("given"), "family": a.get("family")}
                                       for a in p.get("author", [])],
                 published=p.get("published"), publisher=p.get("publisher"),
                 licenses=p.get("license", []))
            for p in data["items"]]
    return _result(query, doc, rows, total=data.get("total-results"),
                   notes=["Bibliographic metadata, not full text. Abstracts may have separate copyright."])


def configured_feeds() -> dict[str, str]:
    try:
        feeds = json.loads(os.environ.get("EXTSEARCH_FEEDS", "{}"))
    except ValueError:
        raise ExtSearchError("bad_argument", "EXTSEARCH_FEEDS must be a JSON object") from None
    if not isinstance(feeds, dict) or len(feeds) > 20:
        raise ExtSearchError("bad_argument", "configure at most 20 feed aliases")
    for alias, url in feeds.items():
        if not re.fullmatch(r"[a-z0-9_-]{1,40}", alias) or not isinstance(url, str):
            raise ExtSearchError("bad_argument", "invalid feed alias or URL")
        try:
            p = urlsplit(url)
            if (p.scheme != "https" or not p.hostname or p.username or p.password or
                    p.port not in (None, 443) or p.hostname in ("localhost", "localhost.localdomain")):
                raise ValueError
            try:
                address = ipaddress.ip_address(p.hostname)
            except ValueError:
                address = None
            if address is not None and not address.is_global:
                raise ValueError
        except ValueError:
            raise ExtSearchError("bad_argument", "feeds must use public HTTPS URLs without credentials") from None
    return feeds


def parse_feed(raw: str, query: str, alias: str, doc: Document) -> list[dict[str, Any]]:
    if "<!DOCTYPE" in raw.upper() or "<!ENTITY" in raw.upper():
        raise ExtSearchError("bad_response", "feed DTDs and entities are not allowed")
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        raise ExtSearchError("bad_response", "invalid RSS/Atom XML") from None
    rows = []
    seen = set()
    for entry in list(root.iter())[:10000]:
        tag = entry.tag.rsplit("}", 1)[-1]
        if tag not in ("item", "entry"):
            continue
        values = {}
        for child in entry:
            key = child.tag.rsplit("}", 1)[-1]
            if key == "link" and child.attrib.get("rel", "alternate") == "alternate":
                values["link"] = child.attrib.get("href") or child.text or ""
            elif key not in values:
                values[key] = "".join(child.itertext())
        title = values.get("title", "")
        snippet = values.get("description") or values.get("summary") or values.get("content", "")
        if query.casefold() not in _text(title + " " + snippet, 20000).casefold():
            continue
        link = _url(values.get("link"))
        if not link or link in seen:
            continue
        seen.add(link)
        rows.append(_row(doc, "feed_entry", f"feed/{alias}", link, title, link, snippet,
                         published=values.get("pubDate") or values.get("published") or values.get("updated")))
        if len(rows) >= 500:
            break
    return rows


async def feed_search(query: str, limit: int = 10, page: int = 1,
                       feeds: list[str] | None = None) -> dict[str, Any]:
    query, limit, page = _arguments(query, limit, page)
    configured = configured_feeds()
    selected = feeds if feeds is not None else list(configured)[:5]
    if not selected or len(selected) > 5 or any(name not in configured for name in selected):
        raise ExtSearchError("bad_argument", "select 1..5 configured feed aliases via EXTSEARCH_FEEDS")
    results, errors = [], {}
    stamp = ""
    for name in dict.fromkeys(selected):
        try:
            doc = await request(configured[name], text=True)
            stamp = doc.retrieved_at
            results.extend(parse_feed(doc.data, query, name, doc))
        except ExtSearchError as exc:
            errors[name] = {"error": exc.code}
    start = (page - 1) * limit
    return {"query": query, "returned": len(results[start:start + limit]), "total": len(results),
            "items": results[start:start + limit], "retrieved_at": stamp or None,
            "partial": bool(errors), "errors": errors,
            "notes": ["Searches only entries present in the configured feeds, not the entire web."]}


KINDS = {
    "repositories": repository_search, "issues": issue_search, "questions": qa_search,
    "packages": package_search, "papers": paper_search, "feeds": feed_search,
    "components": component_search,
}


def discovery_catalog() -> dict[str, Any]:
    return {
        "kinds": list(KINDS),
        "access": {
            "repositories": "GitHub public API; explicit EXTSEARCH_GITHUB_TOKEN optional; no gh login reuse",
            "issues": "GitHub public API; issues only, not private repositories or authenticated code search",
            "questions": "Stack Exchange read API; attribution required; optional app key",
            "packages": "npm full-text search or PyPI exact-name lookup",
            "papers": "Crossref bibliographic metadata, not full text",
            "feeds": "1..5 trusted HTTPS feed aliases from EXTSEARCH_FEEDS; no arbitrary caller URLs",
            "components": "Official Mouser/DigiKey APIs; configured keys/authorized tokens required",
        },
        "limits": {"limit": "1..50", "page": "1..100", "deadline_seconds": 30},
        "network": "Queries go only to the explicitly selected provider. No protection bypass.",
    }


async def discovery_search(kind: str, query: str, *, limit: int = 10, page: int = 1,
                             filters: dict[str, Any] | None = None) -> dict[str, Any]:
    """Explicit vertical selection; never fan a query out to unrelated providers."""
    if kind not in KINDS:
        raise ExtSearchError("bad_argument", f"kind must be one of: {', '.join(KINDS)}")
    if filters is not None and not isinstance(filters, dict):
        raise ExtSearchError("bad_argument", "filters must be an object")
    if any(key in (filters or {}) for key in ("query", "limit", "page")):
        raise ExtSearchError("bad_argument", "filters must not override query/limit/page")
    function = KINDS[kind]
    args = {"query": query, "limit": limit, "page": page, **(filters or {})}
    try:
        inspect.signature(function).bind(**args)
    except TypeError as exc:
        raise ExtSearchError("bad_argument", str(exc)) from None
    for name, value in args.items():
        if not _matches_type(value, get_type_hints(function)[name]):
            raise ExtSearchError("bad_argument", f"invalid type for {name}")
    try:
        import asyncio
        return await asyncio.wait_for(function(**args), timeout=30)
    except asyncio.TimeoutError:
        raise ExtSearchError("timeout", "discovery search exceeded 30 seconds") from None
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ExtSearchError("bad_response", f"{kind}: provider response schema changed") from None
