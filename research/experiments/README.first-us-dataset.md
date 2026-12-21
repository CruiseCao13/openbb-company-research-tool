# EXP-001 — first US financial data snapshot

**Question:** Can a fixed historical dataset be captured and reproduced without silently accepting missing sessions or using filings after its cutoff?

Window: 2020-01-01 through 2024-12-31 (chosen to cover known splits); as-of 2024-12-31 23:59:59 America/New_York. Capture: 2026-12-21 UTC. This is not the latest rolling five years or a certified backtest dataset.

## Observed results

| Symbol | Observed / expected sessions | Selected SEC fact rows | Excluded fact rows | Latest eligible 10-K accession |
|---|---:|---:|---:|---|
| AAPL | 1258 / 1258 | 417 | 340 | 0000320193-24-000123 |
| MSFT | 1258 / 1258 | 188 | 642 | 0000950170-24-087843 |
| NVDA | 1258 / 1258 | 175 | 758 | 0001045810-24-000029 |

All three had zero missing or unexpected sessions against exchange-calendars 4.11.1 (XNAS resolves to XNYS; not an independently certified Nasdaq calendar). Yahoo chart body and yfinance SDK rows agreed within the stated tolerance; this is **same upstream**, not cross-provider validation. Four selected corporate-action spot checks matched: AAPL 4:1 split, MSFT $0.83 dividend, NVDA 4:1 and 10:1 splits. The selected events do not certify total returns or all corporate actions. Yahoo historical OHLC may already reflect splits even with auto_adjust=False; adjusted_close retains vendor basis, not a separately reconstructed series.

SEC submissions and companyfacts bodies, plus latest eligible 10-K primary HTML, were captured for each issuer. Fact rows are filtered using filing accession and acceptance time, not period end alone. This is a current API snapshot filtered at a cutoff, not a complete vintage PIT database; only recent submissions and five selected us-gaap concepts are covered.

Nasdaq independent-price probe returned HTTP 200 with zero comparable rows for all three. An alternative Stooq probe returned a challenge rather than data. Independent price verification and research readiness remain false. Do not treat HTTP success as evidence of usable data.

## Reproduction

Install the research extras in an isolated Python environment:

```sh
python -m pip install -r requirements-research.txt
python research/experiments/first_us_dataset.py --out /private/new-snapshot
python research/experiments/first_us_dataset.py --out /private/new-snapshot --replay
```

Supply an appropriate contact in --user-agent for SEC fair access. Capture needs network; replay requires the recorded dependency versions and checks every captured response digest. Replay twice in this environment produced identical SHA-256 for the manifest, validation JSON and all six Parquet outputs. Capture and replay are distinct operations; a repeat live capture may differ. No vendor raw data is checked into this public repository.

Manifest SHA-256: `6162b042cf27843370d80a8e05ce84ebe22293bf355431098337ccbc52874d57`.
Validation SHA-256: `7d6820463a96459f57bbaddea3fd663878edd912adb811985880c38b38a1f274`.

## Reuse review and limitations

- [exchange-calendars](https://github.com/gerrymanoim/exchange_calendars): 4.11.1, Apache-2.0; reused schedule generation, including a mourning closure test; calendar alias and historical exceptions require independent verification.
- [yfinance](https://github.com/ranaroussi/yfinance): 0.2.66, Apache-2.0 code license, not a market-data redistribution license. Reused SDK, kept original chart payload separately. Independent licensed quote feed still required.
- [Apache Arrow](https://github.com/apache/arrow): PyArrow 21.0.0, Apache-2.0; reused Parquet serialization. Pandas 2.2.3 and existing Pydantic v2 handle tabular and structure validation. Full transitive lock is not yet present.
- [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces): official primary financial source; no custom XBRL parser, no claim to cover full historical filing archives.
- Original contribution is source provenance, acceptance-time screening, missing-session reporting and deterministic replay.
- Existing production Rust flow remains unchanged; the experiment is standalone. A-share fallback recency is only a coarse elapsed-day heuristic, not exchange-calendar certification.
- Next gate: independent price feed, explicit price adjustment/total-return reconstruction, issuer-event coverage and historical PIT completeness. Do not open a trading or performance evaluation phase until those limitations are addressed.

## Report-independent risk preflight

Every successful replay also writes `decision_gate.json`, bound to the manifest and validation JSON by SHA-256. It reports the observed evidence checks and explicit blocking reasons per symbol. All symbols must remain `BLOCKED` / `NO_ACTION` until independent quote reconciliation, complete corporate actions/total return, vintage PIT, out-of-sample strategy evaluation and portfolio/execution risk gates are implemented and validated. No order fields or broker calls are produced; this is not a positive research-readiness certificate. The gate is deterministic and does not use AI, report rendering, PDF or dashboards.
