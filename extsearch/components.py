"""Opt-in component suppliers. No keys, no requests; no automated purchases."""

from __future__ import annotations

import os
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from .errors import ExtSearchError
from .public import request


def _price(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    text = re.sub(r"[^\d.,-]", "", str(raw))
    # Parse only an unambiguous decimal/thousands format; preserve raw otherwise.
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", text):
        return None
    try:
        value = Decimal(text.replace(",", ""))
        return float(value) if value.is_finite() and value >= 0 else None
    except (InvalidOperation, OverflowError):
        return None


def _tier(breaks: list[dict[str, Any]], quantity: int, minimum: Any,
          multiple: Any = None) -> dict[str, Any] | None:
    try:
        if quantity < int(minimum or 1):
            return None
        if multiple is not None and quantity % int(multiple):
            return None
        candidates = [b for b in breaks if 0 < int(b["quantity"]) <= quantity]
        return max(candidates, key=lambda b: int(b["quantity"])) if candidates else None
    except (ValueError, TypeError, KeyError, ZeroDivisionError):
        return None


async def component_search(query: str, limit: int = 10, page: int = 1,
                            provider: str = "mouser", quantity: int = 1,
                            currency: str = "USD", country: str = "US") -> dict[str, Any]:
    if not isinstance(query, str) or not query.strip() or len(query) > 200:
        raise ExtSearchError("bad_argument", "component query must contain 1..200 characters")
    if (type(limit) is not int or not 1 <= limit <= 50 or type(page) is not int or not 1 <= page <= 100
            or type(quantity) is not int or not 1 <= quantity <= 1000000):
        raise ExtSearchError("bad_argument", "invalid limit, page or quantity")
    if not re.fullmatch("[A-Z]{3}", currency) or not re.fullmatch("[A-Z]{2}", country):
        raise ExtSearchError("bad_argument", "currency/country must be uppercase codes")
    rows = []
    if provider == "mouser":
        key = os.environ.get("EXTSEARCH_MOUSER_KEY")
        if not key:
            raise ExtSearchError("unavailable", "configure EXTSEARCH_MOUSER_KEY for the official Search API")
        doc = await request(
            "https://api.mouser.com/api/v1/search/keyword", {"apiKey": key},
            body={"SearchByKeywordRequest": {"keyword": query, "records": limit,
                                            "startingRecord": (page - 1) * limit}},
            ttl=120, min_interval=2.1,
        )
        if doc.data.get("Errors"):
            raise ExtSearchError("bad_response", "Mouser returned an API error; credentials omitted")
        data = doc.data["SearchResults"]
        for p in data["Parts"]:
            breaks = [{"quantity": b.get("Quantity"), "raw_price": b.get("Price"),
                       "currency": b.get("Currency"), "unit_price": _price(b.get("Price"))}
                      for b in p.get("PriceBreaks", [])]
            tier = _tier(breaks, quantity, p.get("Min"), p.get("Mult"))
            rows.append({
                "id": f"mouser:{p['MouserPartNumber']}", "type": "component", "source": "mouser",
                "title": p.get("ManufacturerPartNumber") or p["MouserPartNumber"],
                "url": p.get("ProductDetailUrl"), "snippet": p.get("Description"),
                "manufacturer": p.get("Manufacturer"), "mpn": p.get("ManufacturerPartNumber"),
                "datasheet": p.get("DataSheetUrl"), "availability": p.get("Availability"),
                "minimum_order_quantity": p.get("Min"), "order_multiple": p.get("Mult"),
                "price_breaks": breaks, "quantity": quantity,
                "unit_price": tier["unit_price"] if tier else None,
                "currency": tier["currency"] if tier else None,
                "retrieved_at": doc.retrieved_at,
            })
        total = data.get("NumberOfResult")
        notes = ["Mouser currency comes from returned price breaks, not the requested currency parameter."]
    elif provider == "digikey":
        client_id = os.environ.get("EXTSEARCH_DIGIKEY_CLIENT_ID")
        token = os.environ.get("EXTSEARCH_DIGIKEY_ACCESS_TOKEN")
        if not client_id or not token:
            raise ExtSearchError("unavailable", "configure DigiKey client ID and authorized OAuth access token")
        doc = await request(
            "https://api.digikey.com/products/v4/search/keyword",
            headers={"X-DIGIKEY-Client-Id": client_id, "Authorization": f"Bearer {token}",
                     "X-DIGIKEY-Locale-Site": country, "X-DIGIKEY-Locale-Language": "en",
                     "X-DIGIKEY-Locale-Currency": currency},
            body={"Keywords": query, "Limit": limit, "Offset": (page - 1) * limit},
        )
        for p in doc.data["Products"]:
            for variant in p.get("ProductVariations", []):
                breaks = [{"quantity": b.get("BreakQuantity"), "unit_price": _price(b.get("UnitPrice")),
                           "currency": currency} for b in variant.get("StandardPricing", [])]
                tier = _tier(breaks, quantity, variant.get("MinimumOrderQuantity"))
                rows.append({
                    "id": f"digikey:{variant['DigiKeyProductNumber']}",
                    "type": "component", "source": "digikey",
                    "title": p.get("ManufacturerProductNumber"), "url": p.get("ProductUrl"),
                    "snippet": (p.get("Description") or {}).get("DetailedDescription"),
                    "manufacturer": (p.get("Manufacturer") or {}).get("Name"),
                    "mpn": p.get("ManufacturerProductNumber"), "datasheet": p.get("DatasheetUrl"),
                    "packaging": (variant.get("PackageType") or {}).get("Name"),
                    "minimum_order_quantity": variant.get("MinimumOrderQuantity"),
                    "order_multiple": None, "price_breaks": breaks, "quantity": quantity,
                    "unit_price": tier["unit_price"] if tier else None,
                    "currency": currency, "retrieved_at": doc.retrieved_at,
                })
        total = doc.data.get("ProductsCount")
        notes = ["DigiKey search may be cached upstream. Variants are distinct; shipping/tax are not included."]
    else:
        raise ExtSearchError("bad_argument", "provider must be mouser or digikey")
    return {"query": query, "returned": len(rows[:limit]), "items": rows[:limit],
            "total": total, "retrieved_at": doc.retrieved_at, "cached": doc.cached,
            "notes": [*notes, "Unit prices apply only to the stated quantity; verify MOQ and order multiples."]}
