# extsearch

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/extsearch)](https://pypi.org/project/extsearch/)

**Search marketplaces, repositories, Q&A, packages and papers from Python, CLI, HTTP or MCP.**
Compare offers, inspect per-source failures, and keep useful results when a
marketplace is unavailable.

The registry contains **39 adapters across 17 countries plus global marketplaces**.
An implemented adapter is **not** a guarantee of current availability.
This is an independent, unofficial integration, not a marketplace-endorsed API.

**[Quick start](#quick-start) · [Source status](docs/source-status.md) ·
[Verification report](docs/recheck.md) · [Documentation](docs/index.md) ·
[Offline demo](docs/demo.md)**

## Quick start

The examples below describe this source checkout. A PyPI release may lag behind it.

```bash
git clone https://github.com/viitlk/extSearch
cd extSearch
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .

extsearch doctor
extsearch search esp32 --where rozetka --limit 3 --json
```

On Windows, activate with `.venv\Scripts\activate` instead.
`doctor` is offline by default. The search command sends a live request and its
result depends on marketplace availability.

Already using a published release?

```bash
python -m pip install extsearch         # Python library + CLI
python -m pip install "extsearch[mcp]"   # add MCP
python -m pip install "extsearch[api]"   # add HTTP API
```

### What a partial result means

Rozetka's search endpoint can return IDs while card enrichment is blocked.
extsearch preserves references rather than inventing titles or prices:

```json
{
  "id": "rozetka:468769424",
  "title": "",
  "price": null,
  "url": "https://rozetka.com.ua/ua/468769424/p468769424/",
  "partial": true,
  "details_error": "blocked"
}
```

This is an abbreviated example from the local verification, **not a current
price quote**. Inspect `sources`, `notes` and `partial` in each response.
Strict title, price and rating filters may exclude references with unknown fields.

## Beyond marketplaces (2.3.0)

```bash
extsearch discover repositories "esp32 language:python" --limit 5
extsearch discover issues "repo:python/cpython asyncio"
extsearch discover questions "asyncio cancellation" --filters '{"accepted":true}'
extsearch discover packages "http client"
extsearch discover packages requests --filters '{"registry":"pypi"}'
extsearch discover papers "low power microcontrollers" --filters '{"year_from":2020}'
extsearch search esp32 --where rozetka --no-hydrate --deadline 15 --concurrency 2 --json
```

Choose a category explicitly: results are not mixed with marketplace offers.
GitHub and Crossref work without signup subject to provider quotas; PyPI supports
exact project lookup, not full-text search. RSS needs trusted feed configuration;
Mouser/DigiKey need your explicitly configured API access.

```bash
extsearch saved save esp32-code --kind repositories --query esp32
extsearch saved run esp32-code
extsearch saved history esp32-code
extsearch saved delete esp32-code
```

Saving and running are opt-in local SQLite writes. There is no background
scheduler; missing results do not prove removal or stock changes.
[Discovery, configuration and saved searches](docs/discovery.md).

## Choose your interface

### Python: integrate with a bot or service

```python
import asyncio
from extsearch import ExtSearchError, search

async def main():
    try:
        result = await search("esp32", where="rozetka", limit=3)
    except ExtSearchError as exc:
        print(exc.as_dict())
        return
    for item in result["items"]:
        print(item["id"], item.get("price"), item.get("url"))
    print(result.get("notes", []))

asyncio.run(main())
```

`where` accepts source names, country codes and exclusions:
`"olx,prom"`, `"ua,pl"`, `"all,-ru"`. Start with a small source selection;
`all` fans out to many marketplaces.
[Python reference](docs/library.md).

### MCP: give an AI agent product-search tools

```bash
python -m pip install -e ".[mcp]"
extsearch-mcp
```

Use your environment's absolute `extsearch-mcp` executable path in the client.
The default transport is stdio; this process waits for an MCP client, not
interactive terminal input.

Tools include `marketplace_search`, `marketplace_compare`, `marketplace_select`,
`marketplace_catalog`, and `rozetka_api` with 23 read-only operations.
[Client configuration and tools](docs/mcp.md).

### HTTP: call it from another application

```bash
python -m pip install -e ".[api]"
extsearch-api --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
curl "http://127.0.0.1:8000/search?q=esp32&where=rozetka&limit=3"
```

Interactive schema: <http://127.0.0.1:8000/docs>.
**There is no built-in authentication. Keep it on localhost or a private network.**
[HTTP reference](docs/api.md).

## What is verified?

Local checks cover Python 3.10, 3.12 and 3.14, package builds, clean wheel
installation, CLI entry points, HTTP/OpenAPI and MCP stdio.
The [dated verification report](docs/recheck.md) distinguishes offline tests,
synthetic parser fixtures and real network observations, including measured
coverage and known gaps.

The [CI workflow](.github/workflows/test.yml) checks those Python versions.
[GitHub CI passed for commit `3cfa860`](https://github.com/viitlk/extSearch/actions/runs/48853399950).
Subsequent release-preparation edits still need their own CI run; a previous
passing run is not proof that an unpublished checkout has passed hosted CI.

| Capability | Current evidence |
|---|---|
| 39 source adapters | registered; orchestration contracts tested with synthetic data |
| All 39 live marketplaces | **not** reverified |
| Rozetka search | IDs and pagination observed in local live checks |
| Rozetka card/price enrichment | Cloudflare challenge observed; partial search results retained |
| Rozetka descriptions / characteristics | JSON responses observed |
| 23 Rozetka operations | dispatch/serialization tests; not all live-verified |
| Prices and delivery | best-effort data; check the marketplace before purchasing |

Full [per-source status table](docs/source-status.md).
Historical `verified` / `needs_proxy` registry flags are not current health
guarantees. An HTTP 403 can mean a challenge or access refusal, not necessarily
a geography problem; changing proxies is not a guaranteed solution.

## Diagnose a problem

```bash
extsearch doctor                    # no network requests
extsearch doctor --json             # structured, shareable summary
extsearch doctor --network --json   # opt in: one bounded public search probe
```

Diagnostics omit credentials, proxy addresses and local filesystem paths.
Review any report before sharing it. Installed dependency versions do not prove
that an integration is working.

For bug reports, include the package version, command, source, error code and
`doctor --json` output. Do not include cookies, tokens or personal information.
[Troubleshooting](docs/troubleshooting.md) ·
[Report an issue](https://github.com/viitlk/extSearch/issues).

## Data, safety and limitations

- Requests run from **your machine**, directly or through proxies you configure.
  Marketplaces receive relevant queries; web/content tools also contact their
  search providers and requested sites.
- No built-in analytics or usage-reporting endpoint was found in extsearch's
  own runtime code during this review. This is not a blanket audit of dependencies.
- Response caches and ID-to-URL maps are in process memory. Explicit saved-search
  actions persist queries and up to 20 observations per saved query in SQLite.
  The retained legacy
  browser path can persist a local profile with session credentials.
- Some card URLs are remembered only in the current process. A CLI `select`
invoked in a new process may require another search or return `no_url`.
- Comparison uses approximate title grouping and static FX rates. Variants,
  stock and final checkout prices can differ.
- Not all sources expose prices, ratings or delivery information. Shop-profile
  delivery defaults are not a product-specific delivery quote.
- Some legacy transports have separate rate limiters; configured pacing is not
  a universal process-wide request budget.
- Respect provider terms, permissions and rate limits. No guarantee is made
  that public-facing endpoints permit automated use. Rozetka challenge bypass
  is not implemented.

[Privacy and deployment details](docs/privacy.md) · [Known verification gaps](docs/recheck.md#remaining-limits).

## Develop and contribute

```bash
python -m pip install -e ".[api,mcp,dev]"
python -m pytest tests/ -q          # offline by default
ruff check .
```

Live checks are separate and optional; run them only against sources you are
permitted to access. See [adding a marketplace](docs/adding-a-marketplace.md)
for the adapter contract. A useful contribution includes a sanitized fixture,
a regression test, and an accurate statement of what was actually live-tested.

Use [the release checklist](docs/releasing.md) before publishing.
Code is licensed under [MIT](LICENSE); marketplace data is not.

## Support

Bug reports, reproducible fixtures and pull requests help most.
Optional donations: [support the project](docs/support.md).
