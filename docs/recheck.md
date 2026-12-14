# Full-project recheck

Local review snapshot: **2026-12-11**. Local checks and hosted CI evidence
are distinguished below; this does not mean release preparation is published.

## Verified results

| Check | Result |
|---|---|
| Python 3.10.22 | 195 tests passed |
| Python 3.12.16 | 195 tests passed |
| Python 3.14.10 | 195 tests passed |
| Ruff, whole repository | passed |
| Coverage, Python 3.14 | 51% overall; Rozetka 87%; doctor 98%; discovery 85%; saved searches 90% |
| Build | sdist and wheel succeeded |
| Clean wheel installation, outside source directory | imports from site-packages |
| Installed entry points | extsearch, extsearch-api, extsearch-mcp --help passed |
| Installed HTTP facade | health, OpenAPI, 23-operation discovery, invalid input passed |
| MCP stdio protocol | installed 2.3.0 wheel: initialize and tools/list passed; 21 tools |

One Python 3.10 dependency warning remains: FastAPI uses a deprecated
OpenTelemetry log module. It is not a test failure or an extsearch warning.

## Scope

- All 39 registry sources were tested through orchestration with synthetic
  responses. This verifies namespacing/contracts, not live external markup.
- All 23 Rozetka operations were dispatched against a synthetic transport,
  including argument serialization and validation.
- Added representative parser fixtures: Amazon, eBay, Rakuten, Prom, Bigl,
  OLX price/description, review microdata, delivery/payment, web text extraction
  and content-source failure isolation.
- Tested normal and partial search through Python, CLI, HTTP and MCP wrappers.
- SSE tests cover full result delivery, a single error event and cancellation
  on disconnection.
- Discovery categories use synthetic API fixtures, with argument rejection,
  attribution, feed parsing, refusal/cooldown, cache isolation and secret-redaction
  checks. Mouser and DigiKey have no production-account verification.
- Saved-query tests cover explicit storage, deletion, bounded observations and
  missing-data semantics. Search budget tests cover concurrency and cancellation.
- Offline CI on Python 3.10, 3.12 and 3.14 passed on GitHub for commit `3cfa860`:
  https://github.com/viitlk/extSearch/actions/runs/48853399950 .
  Subsequent version-preparation edits still require their own hosted run.

## Live checks (ordinary requests, no challenge bypass)

| Operation | Observed result |
|---|---|
| Rozetka `esp32` search | 2 references returned; total 614; 11 pages |
| Rozetka batch details | Cloudflare challenge, reported as partial/blocked |
| Rozetka description | JSON object returned |
| Rozetka characteristics | JSON list returned |
| Modrinth public search | JSON hits returned |
| example.com | HTML returned |
| GitHub repositories / issues | one result returned by each public search, without a token |
| Stack Exchange | one question returned, without an application key |
| npm / PyPI | npm search and exact `requests` metadata lookup each returned one result |
| Crossref | one bibliographic result returned |

No claim is made that all 39 marketplaces or all 23 Rozetka operations were
live-verified. No mass requests, regional proxy tests or protection bypasses
were performed.
Discovery live probes used `limit=1`, one ordinary request per API operation.
These observations are a snapshot, not comprehensive pagination/schema coverage.
RSS and Mouser/DigiKey remain fixture-tested only.

## Bugs fixed during this recheck

- Rozetka dispatch accepted invalid argument types, causing HTTP 500 for null
  or list-valued search text. Such inputs now return structured `bad_argument`.
- Product numeric strings are normalized; invalid/negative/non-finite numeric
  data is rejected as `bad_response`. Missing ratings remain unknown.
- Product-card lookup cannot silently return another product from a batch.
- Invalid catalog URL ports and invalid quantities receive structured errors.
- `newest` preserves the adapter's ordering instead of reranking by relevance.
- `min_rating=0` no longer admits unknown ratings.
- Invalid search numbers, inverted bounds and invalid timeouts fail before I/O.
- Malformed adapter results cannot abort otherwise successful sources.
- Cross-currency comparison no longer subtracts amounts in different currencies:
  it uses approximate `savings_usd` when all conversion values exist.
- A zero USD-converted price is not treated as a missing value.
- SSE now delivers the complete result before `done`, emits errors once and
  cancels on disconnect.
- IPv6 proxy syntax and percent-encoded credentials round-trip correctly.
- Freelance domain filtering rejects lookalike hosts.
- Unknown web-search providers return `bad_argument`, not `no_results`.

## Remaining limits

- Overall line coverage is 51%, not 100%. Many marketplace parser branches and
  legacy transports remain untested by deterministic fixtures.
- Marketplace availability depends on geography, rate limits and changing HTML.
  Historical `verified` flags are not current guarantees.
- Rich Rozetka card/price access is still blocked from this environment.
- Comparisons use approximate title grouping and static FX rates; they are not
  accounting-grade or guaranteed variant matches.
- HTTP routes are unauthenticated. Keep the service private and enforce
  outbound network restrictions before exposing web-fetch/proxy configuration.
- Global sessions, caches, proxy pools and multiple legacy rate limiters remain;
  complete lifecycle/per-request isolation is a separate refactor.

## Reproduce offline checks

```bash
python -m pip install -e ".[api,mcp,dev]" pytest-cov build
EXTSEARCH_OFFLINE=1 python -m pytest tests/ -q --cov=extsearch
ruff check .
python -m build
```

The local JSON coverage report is `/tmp/opencode/extsearch-coverage-230.json`.
Build artifacts are under `/tmp/opencode/extsearch-230-dist/`.
