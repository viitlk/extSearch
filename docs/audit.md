# Update review

## Implemented

- Reviewed package structure, marketplace registry/adapters, search orchestration,
  transport, proxy handling, configuration, CLI, MCP, HTTP and the existing tests.
- Added a native Rozetka client with 23 read-only operations. References:
  ALERTua/rozetka_api (archived) and joshua-light/rozetka-mcp.
  No third-party code was copied or added as a runtime dependency.
- Rozetka marketplace search hydrates IDs with batch details, preserving search
  order, deduplicating IDs and retaining total counts.
- Added allowlisted operation dispatch with argument signatures for HTTP/MCP,
  plus CLI access and Python exports.
- Fixed text/JSON cache collisions and caching HTTP 4xx as successful responses.
- Fixed `all,explicit_source` resolution, result counts after slicing, URL hiding,
  canonical source names on selection, and invalid numeric IDs/proxy errors.
- Fixed invalid FX overrides crashing imports and `~` expansion in configured paths.
- SSE disconnects now cancel the running search rather than waiting indefinitely.
- Fixed pytest collecting an async helper twice and checks printing FAIL without
  failing the test. Pytest defaults to offline; live smoke checks remain opt-in
  (`EXTSEARCH_OFFLINE=0`) or available through the standalone script.

## Verification limits / remaining work

Final local checks: 146 offline tests passed on Python 3.10, 3.12 and 3.14; repository-wide Ruff checks passed,
and sdist/wheel builds succeeded. MCP tool discovery includes the two new tools.
See [full-project recheck](recheck.md) for coverage, fixes and explicit limits.

- Local environment: Python 3.14. Other supported Python versions need CI.
- Live baseline smoke script passed before changes. A repeated network run was
  flaky on freelance search; external search engines are not deterministic tests.
- The public Rozetka search endpoint returned six IDs for `fifine k669`.
  The batch details host returned HTTP 403 to ordinary requests. This is exposed
  as `blocked` on raw calls; marketplace search now preserves partial ID/link
  results. Live `esp32` search returned three references with total=614 and
  total_pages=11. No challenge-solving or protection bypass was added.
- Not all 23 operations or 39 marketplace adapters have been live-verified after
  this update. Upstream schema changes remain possible.
- Existing legacy transports still own global sessions and separate rate
  limiters. This update does not claim a complete transport lifecycle refactor.
- HTTP API remains unauthenticated: keep it private, especially proxy
  configuration and web-fetch routes. Production deployment needs authentication,
  outbound network restrictions and request budgets.
- Comparison still groups approximately by title. Cross-currency savings now
  use USD conversions, but variant matching requires a redesign before financial use.
- Legacy browser search is retained for compatibility; normal Rozetka registry
  and catalog wrappers use the public API.
