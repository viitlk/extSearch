"""Read-only Rozetka API integration.

Endpoint references: ALERTua/rozetka_api and joshua-light/rozetka-mcp.
No dependency on their servers, databases, or background crawlers is required.
"""

from __future__ import annotations

import inspect
import math
import os
import types
from typing import Any, Union, get_args, get_origin, get_type_hints
from urllib.parse import urlsplit

from .errors import ExtSearchError
from .net import fetch_json

COMMON = "https://common-api.rozetka.com.ua"
PRODUCT = "https://product-api.rozetka.com.ua"
XL = "https://xl-catalog-api.rozetka.com.ua"


def _positive(value: Any, name: str) -> int:
    try:
        number = int(value)
        if isinstance(value, bool) or number <= 0 or str(number) != str(value):
            raise ValueError
        return number
    except (ValueError, TypeError, OverflowError):
        raise ExtSearchError("bad_argument", f"{name} must be a positive integer") from None


def _ids(values: list[int]) -> list[int]:
    if not isinstance(values, list) or not 1 <= len(values) <= 60:
        raise ExtSearchError("bad_argument", "product_ids must contain 1..60 IDs")
    return list(dict.fromkeys(_positive(v, "product_id") for v in values))


def _catalog_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        port = parts.port
    except (TypeError, ValueError):
        raise ExtSearchError("bad_argument", "invalid catalog URL") from None
    if (parts.scheme != "https" or parts.hostname not in
            {"rozetka.com.ua", "www.rozetka.com.ua"} or parts.username or
            parts.password or port not in (None, 443)):
        raise ExtSearchError("bad_argument", "expected an HTTPS rozetka.com.ua URL")
    return url


class RozetkaClient:
    """Public API client using extsearch's shared cache, pacing and proxy pool."""

    def __init__(self, lang: str | None = None):
        self.lang = lang or os.environ.get("EXTSEARCH_ROZETKA_LANG", "ua")
        if self.lang not in ("ua", "ru"):
            raise ExtSearchError("bad_argument", "lang must be ua or ru")

    async def _get(self, url: str, params: dict[str, Any] | None = None,
                   *, ttl: int = 300) -> Any:
        merged: dict[str, Any] = {"country": "UA", "lang": self.lang}
        for key, value in (params or {}).items():
            if value is None:
                continue
            if isinstance(value, bool):
                value = str(value).lower()
            elif isinstance(value, (list, tuple)):
                value = ",".join(map(str, value))
            merged[key] = value
        payload = await fetch_json(url, merged, source="rozetka", ttl=ttl,
                                   headers={"Accept": "application/json"})
        if isinstance(payload, dict):
            status = payload.get("statusCode", 200)
            if not isinstance(status, int) or payload.get("success") is False or payload.get("errors") or status >= 400:
                raise ExtSearchError("bad_response", "Rozetka returned an API error",
                                     source="rozetka", details={"response": payload})
            return payload.get("data", payload)
        if not isinstance(payload, list):
            raise ExtSearchError("bad_response", "Rozetka returned an invalid JSON envelope", source="rozetka")
        return payload

    async def search(self, text: str, page: int = 1, sort: str | None = None,
                     section_id: int | None = None, producer: str | None = None,
                     seller: str | None = None, price_min: float | None = None,
                     price_max: float | None = None, state: str | None = None) -> Any:
        if not isinstance(text, str) or not text.strip():
            raise ExtSearchError("bad_argument", "text must not be empty")
        for value in (price_min, price_max):
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                      or not math.isfinite(value) or value < 0):
                raise ExtSearchError("bad_argument", "prices must be finite non-negative numbers")
        if section_id is not None:
            section_id = _positive(section_id, "section_id")
        if state not in (None, "new", "used", "refurbished", "stock"):
            raise ExtSearchError("bad_argument", "invalid product state")
        if sort not in (None, "cheap", "expensive", "rank", "novelty"):
            raise ExtSearchError("bad_argument", "sort must be cheap, expensive, rank or novelty")
        if price_min is not None and price_max is not None and price_min > price_max:
            raise ExtSearchError("bad_argument", "price_min must not exceed price_max")
        params = {"text": text, "page": _positive(page, "page"), "sort": sort,
                  "section_id": section_id, "producer": producer, "seller": seller,
                  "state": state, "front-type": "xl"}
        if price_min is not None or price_max is not None:
            params["price"] = f"{price_min if price_min is not None else ''}-{price_max if price_max is not None else ''}"
        return await self._get(f"https://search.rozetka.com.ua/{self.lang}/search/api/v6/", params)

    async def get_products(self, product_ids: list[int]) -> Any:
        return await self._get(f"{COMMON}/v1/api/product/details", {"ids": _ids(product_ids)})

    async def get_product_prices(self, product_ids: list[int]) -> Any:
        return await self._get(f"{COMMON}/v2/goods/get-price/",
                               {"ids": _ids(product_ids), "with_show_in_site": 1,
                                "with_wholesale": 1}, ttl=0)

    async def get_product(self, product_id: int, is_group: bool = False) -> Any:
        return await self._get(f"{COMMON}/v1/api/pages/product/main",
                               {"id": _positive(product_id, "product_id"), "isGroup": is_group})

    async def get_category(self, category_id: int) -> Any:
        return await self._get(f"{XL}/v4/categories/get", {"id": _positive(category_id, "category_id")})

    async def get_category_tree(self) -> Any:
        return await self._get(f"{COMMON}/v2/fat-menu/full", {"front-type": "xl"})

    async def browse_url(self, url: str) -> Any:
        data = await self._get(f"{COMMON}/v1/api/pages/catalog/category", {"url": _catalog_url(url)})
        if isinstance(data, dict) and isinstance(data.get("redirect"), dict):
            canonical = data["redirect"].get("url")
            if canonical:
                return await self._get(f"{COMMON}/v1/api/pages/catalog/category",
                                       {"url": _catalog_url(canonical)})
        return data

    async def browse_category(self, category_id: int, page: int = 1) -> Any:
        category = await self.get_category(category_id)
        url = category["category"]["href"]
        page = _positive(page, "page")
        return await self.browse_url(url + (f"page={page}/" if page > 1 else ""))

    async def get_product_description(self, product_id: int) -> Any:
        return await self._get(f"{PRODUCT}/v4/goods/get-goods-description",
                               {"goodsId": _positive(product_id, "product_id")})

    async def get_product_characteristics(self, product_id: int) -> Any:
        return await self._get(f"{PRODUCT}/v4/goods/get-characteristic",
                               {"goodsId": _positive(product_id, "product_id")})

    async def list_reviews(self, product_id: int, page: int = 1, limit: int = 10,
                           sort: str = "date", type: str = "comment") -> Any:
        if type not in ("comment", "question") or sort not in ("date", "from_buyer", "helpful", "with_attachments"):
            raise ExtSearchError("bad_argument", "invalid review type or sort")
        if not 1 <= limit <= 36:
            raise ExtSearchError("bad_argument", "limit must be 1..36")
        return await self._get(f"{PRODUCT}/v4/comments/get",
                               {"goods": _positive(product_id, "product_id"),
                                "page": _positive(page, "page"), "limit": limit,
                                "sort": sort, "type": type})

    async def get_review_summary(self, product_ids: list[int]) -> Any:
        return await self._get(f"{PRODUCT}/v4/comments/get-goods-total", {"goodsIds": _ids(product_ids)})

    async def get_seller(self, seller_id: int) -> Any:
        return await self._get(f"{COMMON}/v1/api/sellers", {"ids": _positive(seller_id, "seller_id")})

    async def get_seller_by_name(self, name: str) -> Any:
        if not isinstance(name, str) or not name.strip():
            raise ExtSearchError("bad_argument", "name must not be empty")
        return await self._get(f"{COMMON}/v1/api/sellers", {"ids": "undefined", "name": name})

    async def get_seller_rating(self, seller_id: int) -> Any:
        return await self._get(f"{COMMON}/v1/api/sellers/rating", {"id": _positive(seller_id, "seller_id")})

    async def get_super_portals(self) -> Any:
        return await self._get("https://catalog-api.rozetka.com.ua/v0.1/api/super-portals/list")

    async def get_product_seo_tags(self, product_id: int) -> Any:
        return await self._get(f"{PRODUCT}/v4/goods/get-seo-data",
                               {"goodsId": _positive(product_id, "product_id")})

    async def get_product_marketing(self, product_id: int) -> Any:
        product_id = _positive(product_id, "product_id")
        result = {}
        for name, path in (("tags", "get-tags"), ("promotions", "get-promotions"),
                           ("super_offer", "get-super-offer"), ("gifts", "get-gifts")):
            result[name] = await self._get(f"{PRODUCT}/v4/marketing/{path}", {"goodsId": product_id})
        return result

    async def get_product_guarantee(self, product_id: int, category_id: int) -> Any:
        return await self._get(f"{PRODUCT}/v4/goods/get-guarantee",
                               {"goodsId": _positive(product_id, "product_id"),
                                "categoryId": _positive(category_id, "category_id")})

    async def get_product_accessories(self, product_id: int) -> Any:
        return await self._get(f"{COMMON}/v1/api/user/recommendations/accessories",
                               {"id": _positive(product_id, "product_id"), "advAbTestSegment": "b"})

    async def list_review_attachments(self, product_id: int, attachment_type: str = "images",
                                      limit: int = 20, offset: int = 0) -> Any:
        if attachment_type not in ("images", "video") or not 1 <= limit <= 60 or offset < 0:
            raise ExtSearchError("bad_argument", "invalid attachment type, limit or offset")
        return await self._get(f"{PRODUCT}/v4/comments/get-attachments",
                               {"goodsId": _positive(product_id, "product_id"),
                                "type": attachment_type, "limit": limit, "offset": offset})

    async def get_user_location(self) -> Any:
        return await self._get(f"{COMMON}/v2/locations/get-user-city/", ttl=0)

    async def get_city(self, city_id: str) -> Any:
        from uuid import UUID
        try:
            city_id = str(UUID(city_id))
        except (ValueError, TypeError, AttributeError):
            raise ExtSearchError("bad_argument", "city_id must be a UUID") from None
        return await self._get(f"{COMMON}/v1/api/locations/city", {"id": city_id})


OPERATIONS = (
    "search", "get_products", "get_product_prices", "get_product",
    "get_category", "get_category_tree", "browse_url", "browse_category",
    "get_product_description", "get_product_characteristics", "list_reviews",
    "get_review_summary", "get_seller", "get_seller_by_name", "get_seller_rating",
    "get_super_portals", "get_product_seo_tags", "get_product_marketing",
    "get_product_guarantee", "get_product_accessories", "list_review_attachments",
    "get_user_location", "get_city",
)


def _matches_type(value: Any, annotation: Any) -> bool:
    origin = get_origin(annotation)
    if annotation is Any:
        return True
    if origin in (Union, types.UnionType):
        return any(_matches_type(value, choice) for choice in get_args(annotation))
    if origin is list:
        return isinstance(value, list) and all(_matches_type(v, get_args(annotation)[0]) for v in value)
    if annotation is float:
        return type(value) in (int, float) and math.isfinite(value)
    if annotation in (int, bool, str, type(None)):
        return type(value) is annotation
    return True


async def rozetka_call(operation: str, arguments: dict[str, Any] | None = None,
                       lang: str | None = None) -> Any:
    """Call an allowlisted read-only operation; no arbitrary URLs/endpoints."""
    if operation not in OPERATIONS:
        raise ExtSearchError("bad_argument", f"operation must be one of: {', '.join(OPERATIONS)}")
    if arguments is not None and not isinstance(arguments, dict):
        raise ExtSearchError("bad_argument", "arguments must be an object")
    method = getattr(RozetkaClient(lang), operation)
    try:
        inspect.signature(method).bind(**(arguments or {}))
    except TypeError as exc:
        raise ExtSearchError("bad_argument", str(exc)) from None
    hints = get_type_hints(method)
    for name, value in (arguments or {}).items():
        if not _matches_type(value, hints[name]):
            raise ExtSearchError("bad_argument", f"invalid type for {name}", source="rozetka")
    try:
        return await method(**(arguments or {}))
    except (TypeError, ValueError, KeyError) as exc:
        raise ExtSearchError("bad_argument", str(exc), source="rozetka") from None


def normalize_product(item: dict[str, Any], query: str = "") -> dict[str, Any]:
    from .catalog import _relevance, _remember

    if not isinstance(item, dict) or not isinstance(item.get("title", ""), str):
        raise ExtSearchError("bad_response", "Rozetka returned invalid product data", source="rozetka")
    try:
        product_id = _positive(item.get("id"), "product_id")
    except ExtSearchError:
        raise ExtSearchError("bad_response", "Rozetka returned invalid product ID", source="rozetka") from None
    def number(key: str) -> float | None:
        value = item.get(key)
        if value is None or value == "" or isinstance(value, bool):
            return None
        try:
            result = float(value)
        except (ValueError, TypeError, OverflowError):
            raise ExtSearchError("bad_response", f"Rozetka returned invalid {key}", source="rozetka") from None
        if not math.isfinite(result) or result < 0:
            raise ExtSearchError("bad_response", f"Rozetka returned invalid {key}", source="rozetka")
        return result

    row = {"id": product_id, "title": item.get("title") or "", "price": number("price"),
           "old_price": number("old_price") or None, "currency": "UAH",
           "state": item.get("state"), "availability": item.get("sell_status"),
           "business": True, "city": None, "rating": number("comments_mark"),
           "reviews_count": number("comments_amount"),
           "category_id": item.get("category_id"), "brand": item.get("brand"),
           "seller": item.get("seller"), "images": item.get("images"),
           "relevance": _relevance(query, item.get("title") or ""),
           "url": item.get("href") or f"https://rozetka.com.ua/ua/{item['id']}/p{item['id']}/"}
    _remember("rozetka", row["id"], row["url"], row)
    return row


def _reference(product_id: int, error: str) -> dict[str, Any]:
    """A search hit is not a product card: leave unavailable fields unknown."""
    return {"id": product_id, "title": "", "price": None, "currency": "UAH",
            "rating": None, "reviews_count": None, "relevance": 0,
            "url": f"https://rozetka.com.ua/ua/{product_id}/p{product_id}/",
            "partial": True, "details_error": error, "data_source": "search_ids"}


async def search_products(query: str, *, limit: int = 10, page: int = 1,
                           price_min: float | None = None, price_max: float | None = None,
                           sort: str | None = None, strict: bool = False,
                           include_urls: bool = True, hydrate: bool = True,
                           **_: Any) -> dict[str, Any]:
    from .catalog import _finish

    limit = max(1, min(_positive(limit, "limit"), 50))
    client = RozetkaClient()
    data = await client.search(query, page=page, sort={
        "cheapest": "cheap", "expensive": "expensive", "newest": "novelty",
    }.get(sort), price_min=price_min, price_max=price_max)
    if not isinstance(data, dict) or not isinstance(data.get("goods"), list):
        raise ExtSearchError("bad_response", "Rozetka search did not return goods", source="rozetka")
    try:
        ids = list(dict.fromkeys(_positive(g["id"], "product_id") for g in data["goods"]
                                 if isinstance(g, dict) and g.get("id")))[:60]
    except ExtSearchError:
        raise ExtSearchError("bad_response", "Rozetka returned invalid product IDs", source="rozetka") from None
    hydration_error = None
    try:
        products = await client.get_products(ids) if ids and hydrate else []
    except ExtSearchError as exc:
        # Preserve public search results without retrying protected hosts or
        # inventing product data. Raw API operations still report their errors.
        if exc.code not in ("blocked", "network", "timeout", "rate_limited", "server_error"):
            raise
        hydration_error = exc.as_dict()
        products = []
    if not isinstance(products, list):
        raise ExtSearchError("bad_response", "Rozetka details did not return a list", source="rozetka")
    by_id = {str(p["id"]): p for p in products if isinstance(p, dict) and p.get("id")}
    rows = [normalize_product(by_id[str(i)], query) if str(i) in by_id
            else _reference(i, hydration_error["error"] if hydration_error else
                            "missing_details" if hydrate else "not_requested")
            for i in ids]
    quantities = data.get("quantities") or {}
    if not isinstance(quantities, dict):
        raise ExtSearchError("bad_response", "Rozetka returned invalid quantities", source="rozetka")
    result = _finish(rows, total=quantities.get("goods_quantity_total_found", len(rows)),
                     page=page, limit=limit, price_min=price_min, price_max=price_max,
                     sort=sort, strict=strict, query=query, source="rozetka", include_urls=include_urls)
    result["pagination"] = data.get("pagination", {})
    partial_count = sum(bool(row.get("partial")) for row in rows)
    if partial_count:
        result["partial"] = True
        result["unhydrated"] = partial_count
        result["notes"] = [
            f"Rozetka: {partial_count} search hits have IDs only; titles, prices and ratings are unavailable. "
            "Price/title/rating filters can exclude these references."
        ]
        if hydration_error:
            result["hydration_error"] = hydration_error
    return result


async def get_product_card(product_id: Any, max_description_chars: int = 600) -> dict[str, Any]:
    from . import details

    product_id = _positive(product_id, "product_id")
    products = await RozetkaClient().get_products([product_id])
    if not isinstance(products, list):
        raise ExtSearchError("bad_response", "Rozetka details did not return a list", source="rozetka")
    product = next((p for p in products if isinstance(p, dict)
                    and str(p.get("id")) == str(product_id)), None)
    if product is None:
        raise ExtSearchError("not_found", f"Rozetka product {product_id} not found", source="rozetka")
    row = normalize_product(product)
    docket = product.get("docket")
    description = docket if isinstance(docket, str) else ""
    if max_description_chars and len(description) > max_description_chars:
        description = description[:max_description_chars].rstrip() + "…"
    row.update(source="rozetka", country="ua", description=description)
    row.update(details.enrich("", details.SHOPS["rozetka"]))
    row["reviews"] = {"rating": row["rating"], "count": row["reviews_count"],
                      "items": [], "source": "rozetka_api"}
    return row
