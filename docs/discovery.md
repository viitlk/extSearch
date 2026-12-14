# Discovery and saved searches (2.3.0)

These categories use documented APIs without browser impersonation, challenge
bypass or automatic retries. Queries go only to the chosen category/provider.
Fixtures verify contracts; a small public-API smoke check is recorded in the
[verification report](recheck.md). Neither guarantees future provider availability.

| Kind | Provider | Optional filters |
|---|---|---|
| `repositories` | GitHub repositories | `sort`: best-match, stars, updated |
| `issues` | GitHub issues (not PRs or code search) | `state`: all, open, closed |
| `questions` | Stack Exchange | `site`, `accepted`, `tagged` |
| `packages` | npm search / PyPI exact project lookup | `registry`: npm, pypi |
| `papers` | Crossref bibliographic metadata | `year_from` |
| `feeds` | Configured RSS/Atom snapshots | `feeds`: list of configured aliases |
| `components` | Official Mouser / DigiKey APIs | `provider`, `quantity`, `currency`, `country` |

All categories accept `query`, `limit` (1–50), `page` (1–100).
The generic `discovery_search` interface enforces a 30-second overall deadline;
direct provider functions use individual transport timeouts.
Results include `id`, `type`, `source`, `title`, `url`, `snippet` and
`retrieved_at`; missing metadata remains unknown. `total` can be unknown.
The retrieved timestamp belongs to the fetched response, including cache hits.
Response validation rejects bodies over 2 MiB after download; it is not a
streaming download-size budget. Redirects are not followed.
Rate refusals are not retried; cooldowns and a short memory cache reduce requests.
Provider daily quotas are not a durable, cross-process budget.

## Interfaces

```python
from extsearch import discovery_search

result = await discovery_search(
    "packages", "requests", filters={"registry": "pypi"}
)
```

```bash
extsearch discover repositories "esp32 language:python" --limit 5
curl -X POST http://127.0.0.1:8000/discover/papers \
  -H 'Content-Type: application/json' \
  -d '{"query":"microcontrollers","filters":{"year_from":2020}}'
```

HTTP discovery catalogue: `GET /discovery/sources`.
MCP tools: `repository_search`, `issue_search`, `qa_search`, `package_search`,
`paper_search`, `feed_search`, `component_search`, `discovery_sources`,
`saved_search`. Provider filters become named MCP arguments.

## Explicit configuration

No existing `gh` login, `GITHUB_TOKEN`, browser cookies or git credentials are
borrowed. Set only the integrations you intend to use:

- `EXTSEARCH_GITHUB_TOKEN`: optional GitHub token; permissions control access.
  Do not configure a private-access token unless that access is intended.
- `EXTSEARCH_STACKEXCHANGE_KEY`: optional Stack Exchange application key.
- `EXTSEARCH_MOUSER_KEY`: official Mouser Search API key.
- `EXTSEARCH_DIGIKEY_CLIENT_ID`, `EXTSEARCH_DIGIKEY_ACCESS_TOKEN`: registered
  DigiKey app and authorized OAuth token. Token acquisition/refresh is external.
- `EXTSEARCH_FEEDS`: JSON object, for example
  `{"engineering":"https://example.com/feed.xml"}`.

Feeds accept only trusted administrator-configured HTTPS URLs, no credentials
or non-public literal IPs. At most five selected aliases are fetched per search;
only entries currently present in those feeds are searched. DNS names are not
pinned or resolved against an internal-network denylist: enforce outbound
network restrictions for deployments, and do not accept untrusted configuration.

Stack Exchange excerpts carry author/link and content-license metadata; preserve
attribution and comply with the indicated license. Crossref returns metadata,
not unrestricted paper full texts.

Component integrations need approved access and are **fixture-tested, not
production-account verified**. Mouser requests are paced at least 2.1 seconds
apart through the shared limiter; external usage and daily quotas remain your
responsibility. Price breaks, MOQ and packaging matter. Unknown prices are not
zero; shipping/taxes are excluded. Mouser currency is read from returned tiers,
not forced by the `currency` argument. DigiKey packaging variants remain separate;
`total` counts provider products, while `returned` counts displayed variants.
When variants exceed `limit`, excess variants are omitted from that page.

## Saved searches

```bash
extsearch saved save papers --kind papers --query "low power" \
  --options '{"limit":5,"filters":{"year_from":2020}}'
extsearch saved list
extsearch saved run papers
extsearch saved history papers
extsearch saved delete papers
```

Python: `SavedSearches` or `saved_search(action, ...)`.
HTTP: `POST /saved/{action}` with `name`, `kind`, `query`, `options` as applicable.
MCP: `saved_search`. HTTP/MCP callers can read and modify the same local store:
these interfaces are for trusted clients only.

Only explicit `save`/`run` actions persist data. New database files use owner-only
permissions on supported systems. Default path:
`EXTSEARCH_HOME/saved-searches.sqlite3` (see the configured home in `config.py`).
No automatic scheduling, alerts, telemetry or private-file indexing is enabled.
Names cannot overwrite an existing saved query; delete explicitly first.

Each saved query retains up to 20 snapshots, including query results and excerpts.
`history` lists observation IDs/timestamps; `run` returns the current result and
observed new IDs or same-currency price changes. Missing rows, unknown prices
and truncated result pages are not proof of removal, sale or stock changes.
Delete cascades history records but is not forensic secure erasure.

## Marketplace budgets

Python `search`, MCP `marketplace_search`, HTTP search bodies and the CLI support
`deadline` (default 45 seconds), `concurrency` (default 6) and `hydrate`.
CLI spelling: `--deadline`, `--concurrency`, `--no-hydrate`.
Completed sources survive a deadline; unfinished ones report `timeout`.
The deadline includes optional detail enrichment.
`hydrate=False` suppresses Rozetka card requests, preserving IDs/links and
`details_error: "not_requested"` with unknown prices.
