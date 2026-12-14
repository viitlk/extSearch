# Data handling and safe deployment

## Runtime network access

extsearch runs requests locally; it is not a hosted search service.

- Marketplace searches send the query and relevant filters to the selected sites.
- Web search contacts DuckDuckGo/Bing; fetching content contacts the requested pages.
- Video, mod and freelance tools contact their providers or search engines.
- Discovery sends queries to the selected GitHub, Stack Exchange, npm, PyPI,
  Crossref or component API; configured feed aliases contact their feed hosts.
- Configured proxies carry those requests and may observe connection metadata.

Review of extsearch's own runtime code found no built-in analytics, crash-upload
or usage-reporting endpoint. This does not certify all third-party dependencies,
your MCP host, shell history, reverse proxy, or operating-system logging.
For example, MCP/HTTP frameworks may provide their own instrumentation hooks.

## Local storage

Normal response caches, remembered product URLs and search rows are held in
process memory. They are lost when the process exits; they are not a persistent
price-history database unless you explicitly use saved searches.

`saved save` stores query/options; `saved run` stores up to 20 result snapshots
per saved query, including excerpts and observed prices, in a local SQLite file.
`saved delete` removes that query and its observation records, not forensic traces.
There is no background scheduler. HTTP/MCP saved-search actions access the same
store and must be limited to trusted callers. See [configuration](discovery.md).

`EXTSEARCH_HOME`, `EXTSEARCH_CACHE_DIR` and `EXTSEARCH_PROFILE_DIR` configure
paths. Merely configuring a cache directory does not enable persistent response
caching. The retained legacy browser flow and warm-up script can create a
persistent browser profile; treat its cookies as credentials.

Development tools, tests and commands you run may write logs, artifacts or
reports separately. Shell history and client conversation storage are outside
extsearch's control.

## Doctor reports

`extsearch doctor` is offline by default. It reports installed versions,
numeric settings, adapter count, whether local storage exists, and boolean
presence indicators for optional integration credentials/configuration.
It does not print the path, proxy hosts, credentials, environment dumps,
search history, or fetched product data.

`--network` explicitly enables one public Rozetka search probe, with a fixed
`esp32` query, no hydration, no application retries and a bounded timeout.
It sends no installation report to a central server. A failure returns an
error code, not an upstream error body that might contain secrets.

Review reports before sharing. Even package versions and OS information can
be sensitive in some environments.

## HTTP and MCP deployment

- The HTTP API has no built-in authentication. Bind to localhost by default.
- For remote deployments add authentication, authorization, request budgets
  and outbound network restrictions.
- `/web/get` fetches user-supplied URLs. Do not expose it to untrusted callers
  without blocking access to internal networks and metadata services.
- Proxy configuration changes process-wide state. Do not share an instance
  between untrusted tenants.
- MCP tools are callable by the client/agent you connect. Grant access only
  to clients you trust.
- Caches, sessions and proxy settings are process-wide; full tenant isolation
  and a unified request budget are not provided.

## Reporting security concerns

Never post credentials, cookies or private data in public issues. Use a private
maintainer contact if one is available on the repository owner's profile.
No dedicated private security inbox or response-time guarantee is currently
documented by this project.
