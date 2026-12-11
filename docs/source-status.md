# Source availability: implementation is not live verification

This table describes the local review documented in [recheck.md](recheck.md).
It is a snapshot, not a live status dashboard.

- **Implemented** means an adapter exists, not that the service currently accepts it.
- **Not rechecked** means no current live result is asserted.
- **Not implemented** means the registry has no card getter.
- **Partial** means only search references are available when enrichment fails.
- No observed card prices means price availability is unknown, not zero.

All 39 sources have synthetic orchestration-contract tests. Only the Rozetka
observations below are part of the latest marketplace live check. Historical
`verified` flags lack a per-source timestamp and should not be treated as
current evidence.

| Source | Region | Search | Card adapter | Prices in latest check | Last live evidence |
|---|---|---|---|---|---|
| allo | ua | implemented | implemented | not rechecked | not recorded here |
| auto | ua | implemented, opt-in | implemented | not rechecked | not recorded here |
| bigl | ua | implemented | implemented | not rechecked | not recorded here |
| brain | ua | implemented | implemented | not rechecked | not recorded here |
| comfy | ua | implemented | implemented | not rechecked | not recorded here |
| ctrs | ua | implemented | implemented | not rechecked | not recorded here |
| epicentr | ua | implemented | implemented | not rechecked | not recorded here |
| foxtrot | ua | implemented | implemented | not rechecked | not recorded here |
| kasta | ua | implemented | implemented | not rechecked | not recorded here |
| makeup | ua | implemented | implemented | not rechecked | not recorded here |
| moyo | ua | implemented | implemented | not rechecked | not recorded here |
| olx | ua | implemented | implemented | not rechecked | not recorded here |
| prom | ua | implemented | implemented | not rechecked | not recorded here |
| rozetka | ua | observed IDs; partial enrichment | implemented; challenge observed | unavailable in partial results | local review, 2026-12-11 |
| shafa | ua | implemented | implemented | not rechecked | not recorded here |
| allegro | pl | implemented | not implemented | not rechecked | not recorded here |
| olx_pl | pl | implemented | implemented | not rechecked | not recorded here |
| olx_ro | ro | implemented | implemented | not rechecked | not recorded here |
| olx_bg | bg | implemented | implemented | not rechecked | not recorded here |
| olx_pt | pt | implemented | implemented | not rechecked | not recorded here |
| kaspi | kz | implemented | not implemented | not rechecked | not recorded here |
| olx_kz | kz | implemented | implemented | not rechecked | not recorded here |
| olx_uz | uz | implemented | implemented | not rechecked | not recorded here |
| ozon | ru | implemented | not implemented | not rechecked | not recorded here |
| wildberries | ru | implemented | not implemented | not rechecked | not recorded here |
| yandex_market | ru | implemented | implemented | not rechecked | not recorded here |
| amazon | us | implemented | implemented | not rechecked | not recorded here |
| ebay | us | implemented | implemented | not rechecked | not recorded here |
| walmart | us | implemented | not implemented | not rechecked | not recorded here |
| amazon_gb | gb | implemented | implemented | not rechecked | not recorded here |
| amazon_de | de | implemented | implemented | not rechecked | not recorded here |
| amazon_fr | fr | implemented | implemented | not rechecked | not recorded here |
| amazon_it | it | implemented | implemented | not rechecked | not recorded here |
| amazon_es | es | implemented | implemented | not rechecked | not recorded here |
| rakuten | jp | implemented | implemented | not rechecked | not recorded here |
| flipkart | in | implemented | not implemented | not rechecked | not recorded here |
| shopee_sg | sg | implemented | not implemented | not rechecked | not recorded here |
| alibaba | global | implemented | not implemented | not rechecked | not recorded here |
| aliexpress | global | implemented | implemented | not rechecked | not recorded here |

Rozetka descriptions and characteristics returned JSON independently of card
enrichment. That does not establish card-price access or validate all 23 operations.
See [Rozetka](rozetka.md) for partial-result semantics.

## Update policy

When contributing a status update, record date, package version, source,
operation, query/category, whether enrichment succeeded, and error codes.
State whether the result was observed from an ordinary connection or a
configured permitted network. Redact IPs and credentials. Do not infer a
working parser from an HTTP 200 alone.
