# Historical data integrity and decision follow-up

**NO_ACTION.** The original historical screen is frozen. All diagnostics here
are retrospective and the new issuer cohort never enters the prior models.
See the [design](DESIGN.md), [aggregate results](evidence/summary.json) and
[92 private input hashes](inputs.json). The previous development years were
already inspected. No prospective cohort or independent pair of daily
providers has been secured.

## Private replay

Use the portable private release outside the repository. The release includes
the original DuckDB, three frozen prediction inputs, SEC evidence, 36 EDGA
archives and a 24-quarter extract of the pinned legacy quotes. Check the
included SHA256SUMS.txt after extraction. From the checkout with Python 3.12
and PRIVATE set to the extraction root, use a new result directory.

```sh
python -m pip install -r requirements-exp004.txt pytest
OPENBLAS_NUM_THREADS=1 python -m research integrity --snapshot "$PRIVATE/snapshot" --output "$PRIVATE/new-results"
python -m research.panel.integrity.reference > "$PRIVATE/references.csv"
Rscript --vanilla validation/integrity.R "$PRIVATE/references.csv"
```

The output integrity.duckdb contains the separate company cohort, filing
windows, exit evidence, quote differences, monthly total returns, execution
cells, valuation exclusions and scenarios, paired predictions and action
comparisons. The original verified.duckdb contains the preceding panel.
Use the security, issuer and filing identifier appropriate to each table.
Avoid joins by ticker alone. DuckDB files can differ in physical layout.
Compare keyed records, numerical results and the public summaries.

## Data audit

* [WRDS and Sharadar probes](official_preview.md) yielded zero study-grade
  daily records. Do not treat the WRDS monthly demo as a terminal return
  feed or use another Yahoo copy as independent confirmation.
* [Reconciliation](evidence/audit.json) checked 629,174 ticker sessions in
  2013–17. Nine measures identified 155,387 threshold crossings on 72,503
  distinct rows. The principal label is a proposed explanation. All flags
  remain available. A ratio match or shift does not establish vendor fault.
  Complete months require the full exchange calendar and predecessor.
  The linked-day screen also requires a preceding manager match.
  The strict screen rejects most dividend events, including legitimate
  differences between price-only and total return series. Only 21 of
  5,398 strict months report dividends. Never use these exclusions to trade.
* [Exit evidence](../settlement_sources.csv) covers eight old common issues
  from ten SEC filings. Three cash transactions, three explicit no-recovery
  cases, one stock swap and one mixed distribution. No verified pre-exit
  prices. All eight return labels are missing. Effective dates, shareholder
  record dates, filing dates and receipt dates have different meanings.
* [Original and amended financial statements](../FILING_CLOCK.md) compare
  30 raw submissions and enforce expiry at the first subsequent session.
  [Additional 13F candidates](../BROAD.md) span 2,581 CIKs under one manager.
  Size bands use lagged proxies. Firms can change bands. [Coverage](evidence/broad.json)
  retains missing prices and actual losses. This is a selected opportunity
  set with provisional identities, no general-market survival claim.

## What changed the interpretation

* H5 improved pooled downside prediction MSE by 0.521% over 11,023 pairs.
  On the 463 with clean linked prior and outcome windows (no cash records)
  the gain was 0.282%. The equal-month gain intervals both include zero.
  These tests share dates and securities. R independently checks the
  pooled arithmetic and calendar HAC in six diagnostic cuts using
  [public monthly errors](evidence/mse_monthly.csv).
* [EDGA execution study](../EXECUTIONS.md) covers market and marketable
  limit orders of 100–499 shares. Pooled half-spreads reflect venue reports.
  No execution on behalf of a user occurred. The H5 contrast on 5,611
  observations is inconclusive under both weights. Sparse outliers and
  indefinite cluster covariance weaken the estimates. Do not substitute
  these costs into unrelated simulated fills. The replay also checks
  9,374 reported cells by a separate CSV reader.
* 45 SEC Companyfacts requests produced 110 candidate original filings.
  Two failed share checks. The 108 accepted records from 43 issuers pass
  a limited cash, shares and pricing gate. Both SEC representations have
  a common upstream. Corporate action history and identity are incomplete.
  The reference scenario discounts CFO less cash PP&E at 10%, assuming
  no net borrowing, with 2% growth. The median ratio to market is 0.624.
  Reverse DCF needs median annual growth of 13.51% for five years under
  that rate and a 2% terminal rate. This is assumption sensitivity only.
  The next full fiscal year's cash was observable for 100 filings. Part
  of that fiscal year can already have elapsed at forecast time. Scaled
  median absolute error was 24.95% against 23.01% for no growth, even
  though 2% growth had lower error in 61 of 100 comparisons. Denominator
  is initial proxy cash. No claim of fair market value or validated edge.
* Across 57 first-choice months, adding the liquidity input left the count
  of 0.5% worst-day stock-contribution breaches unchanged at 24. At 10 bp
  per side the constrained holding averaged 0.249% monthly vs 0.277% for
  the same gross market exposure and 0.500% for matched trailing volatility.
  Both paired intervals include zero. Budget tests use the starting weight
  times worst daily stock loss, excluding cash and costs. They are not
  simulated intraday limits or guarantees. The archive supplies the
  opportunity-cost, downside, fee and forecast comparisons.

Public CI verifies implementation boundaries and aggregate arithmetic. Full
replay requires private inputs. The original WRDS sample and bulk source
archives are excluded. Their retrieval evidence is retained.
