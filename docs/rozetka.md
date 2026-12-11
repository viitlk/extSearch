# Rozetka

Native, read-only integration referencing the endpoint contracts documented in
[ALERTua/rozetka_api](https://github.com/ALERTua/rozetka_api) and
[joshua-light/rozetka-mcp](https://github.com/joshua-light/rozetka-mcp).
Neither project is installed as a dependency. ALERTua's project is archived and
requires Python 3.13 plus database/crawler dependencies; extsearch remains Python 3.10+.
No upstream source code is vendored.

Search now uses the public search API and batch product details, not browser
automation. Rozetka participates in `where="ua"` and `where="all"`.
The API is unofficial; availability and response formats can change.
HTTP errors and blocks are reported, not worked around.

```python
from extsearch import search, select, RozetkaClient, rozetka_call

results = await search("fifine k669", where="rozetka", limit=5)
if results.get("partial"):
    print(results["notes"])  # available IDs/links, unavailable card fields
else:
    card = await select(results["items"][0]["id"])
reviews = await rozetka_call("list_reviews", {"product_id": 529127694, "limit": 3})
prices = await RozetkaClient().get_product_prices([529127694])
```

## Operations

- `search(text, page=1, sort=None, section_id=None, producer=None, seller=None,
  price_min=None, price_max=None, state=None)`
- `get_products(product_ids)`, `get_product_prices(product_ids)` — 1..60 IDs;
  price refresh bypasses the cache.
- `get_product(product_id, is_group=False)` — full upstream payload.
- `get_product_description(product_id)`, `get_product_characteristics(product_id)`
- `get_category(category_id)`, `get_category_tree()`
- `browse_category(category_id, page=1)`, `browse_url(url)`
- `list_reviews(product_id, page=1, limit=10, sort="date", type="comment")`
- `get_review_summary(product_ids)`
- `get_seller(seller_id)`, `get_seller_by_name(name)`, `get_seller_rating(seller_id)`
- `get_super_portals()`, `get_product_seo_tags(product_id)`
- `get_product_marketing(product_id)` — tags, promotions, super offer, gifts.
- `get_product_guarantee(product_id, category_id)`, `get_product_accessories(product_id)`
- `list_review_attachments(product_id, attachment_type="images", limit=20, offset=0)`
- `get_user_location()`, `get_city(city_id)` — UUID city identifier.

Raw API methods return upstream data after removing the `data` envelope.
`search()` / `select()` return extsearch-normalized products.
Search sorts: `cheap`, `expensive`, `rank`, `novelty` for the raw client;
standard extsearch sorts for marketplace search.
Language: `EXTSEARCH_ROZETKA_LANG=ua` (default), or `RozetkaClient(lang="ua")`.
Transport uses extsearch's existing shared cache, request pacing and proxy settings.
There is no separately owned client session to close.

Live check on this environment: the search endpoint returns IDs, but the batch
details host returns HTTP 403 to ordinary HTTP requests. Marketplace search now
returns available IDs and links with `partial: true` instead of losing the results.
Raw card/price operations still return `blocked`. No protection bypass is implemented.
The 23 operations are implemented, but not all are live-verified.

## Partial results

When enrichment is blocked or temporarily unavailable, search references have:

```json
{
  "id": "rozetka:468769424",
  "title": "",
  "price": null,
  "rating": null,
  "url": "https://rozetka.com.ua/ua/468769424/p468769424/",
  "partial": true,
  "details_error": "blocked",
  "data_source": "search_ids"
}
```

`sources.rozetka` preserves the upstream `total`, `pagination`, `unhydrated`
count and structured `hydration_error`. `unhydrated` counts the fetched search
page, not only the final sliced results. Warnings also appear in top-level
`notes`; progress reports `status: "partial"`.

No names, ratings, prices or product availability are invented. Strict title,
price and minimum-rating filters may exclude references with unknown fields.
`include_urls=False` still hides URLs. `details=N` does not repeat failed
hydration for these references. A missing item in a successful batch becomes a
reference with `details_error: "missing_details"`. Invalid response schemas
remain errors, rather than being silently treated as valid empty results.

Example live verification: `esp32`, `limit=3` returned three references,
`total=614`, `page_size=60`, `total_pages=11`.

## MCP

`rozetka_operations` lists operations and argument signatures.
`rozetka_api(operation, arguments, lang="ua")` executes one operation.
Existing `marketplace_search` / `marketplace_select` also support Rozetka.

## HTTP

`GET /rozetka/operations` lists signatures.

```bash
curl -X POST http://127.0.0.1:8000/rozetka/list_reviews \
  -H 'Content-Type: application/json' \
  -d '{"arguments":{"product_id":529127694,"limit":3},"lang":"ua"}'
```

## CLI

```bash
extsearch search "fifine k669" --where rozetka --json
extsearch rozetka get_product_prices --arguments '{"product_ids":[529127694]}'
```

## Checks

```bash
EXTSEARCH_OFFLINE=1 .venv/bin/python -m pytest tests/ -q
.venv/bin/python tests/smoke_test.py   # optional live checks
```
