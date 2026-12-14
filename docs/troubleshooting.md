# Troubleshooting

## Start offline

```bash
extsearch doctor --json
extsearch sources --json
```

`doctor` does not contact marketplaces by default and omits proxy addresses,
credentials and local paths. Installed versions do not prove live source health.
`sources` reports adapter capabilities and historical flags, not current uptime.

For one bounded public search probe, explicitly opt in:

```bash
extsearch doctor --network --json
```

This checks only Rozetka search, not card access. It makes no application-level
retries, does not create a browser profile and does not solve challenges.

## Interpret the result

| Symptom | Possible cause | Next step |
|---|---|---|
| `bad_argument` | wrong input, source, type or bounds | check the API schema and catalog |
| `blocked` / HTTP 403 | access refusal, challenge or a network policy | inspect the code/reason; seek approved access, do not retry blindly |
| `rate_limited` / HTTP 429 | request budget exceeded | pause and lower request volume |
| `network` / `timeout` | connectivity or a slow service | check connectivity and use a bounded timeout |
| `bad_response` / `no_state` | invalid JSON or changed markup | report a sanitized fixture and source/version |
| `no_results` | empty query result, filters, or source failures | inspect `sources`/`notes`; narrow sources and review filters |
| `partial: true` | search succeeded but some enrichment did not | keep available references; treat missing fields as unknown |
| `no_url` | a required URL was only remembered in another process | search and select in the same long-lived process |
| `unavailable` | no card parser is implemented | use search references; see source-status table |

A single-source error is normally raised as its specific error code.
A multi-source search can return useful items with per-source errors.
If none return items, inspect `no_results.details.sources`.

## Rozetka

Normal search uses the public search API, not the retained legacy browser path.
Card enrichment can receive a Cloudflare challenge. Search then preserves IDs
and links with `partial: true`; names/prices are not fabricated.
`select()` and raw card/price operations may still return `blocked`.

Descriptions and characteristics are separate operations and were observed
returning JSON in the local review. This is not a guarantee of future availability.
[Rozetka details](rozetka.md) · [Observed status](source-status.md).

## MCP client shows no tools

1. Use the absolute executable path from the environment where `extsearch[mcp]`
   is installed.
2. Check `extsearch doctor` for the optional MCP package.
3. The default server uses stdio and waits for an MCP client; an idle terminal
   is not proof of a hung server.
4. Inspect the client's stderr logs, redacting secrets before sharing.
5. Follow [MCP configuration](mcp.md).

## HTTP deployment

`502` maps to several upstream failures: read `detail.error`, not just the
status. An available marketplace search may still contain per-source errors.
The SSE route delivers `result` before `done`; disconnecting cancels the search.

The API has no built-in authentication. Keep it private, especially the
user-supplied URL fetch and process-wide proxy configuration routes.
[Privacy and deployment](privacy.md).

## Performance and accuracy

- Prefer a small `where` selection to `all`; each adapter adds requests.
- Keep `details` small. Enrichment can add requests and can fail independently.
- Legacy transports use separate limiters; do not assume one global budget.
- Caches and URL maps are in memory, per process. Extra workers increase traffic.
- Many foreign adapters round prices to integers; Rozetka can preserve decimals.
- FX rates and title grouping are approximate. Verify variants, shipping,
  availability and final price on the original marketplace.
- A rating filter can exclude sources with unknown ratings, even with a zero floor.

## Report a bug

Include the version, command/source, error code and `doctor --json` output.
Add a minimal sanitized example response or fixture when permitted.
Do not post tokens, cookies, private buyer/seller data or raw proxy credentials.
Live diagnostic tools contact real services; run them only where permitted.
