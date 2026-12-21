# WHR rebuild diagnostic v1 · NO_ACTION

The owner reported that the original private release is likely absent locally
and authorized a new capture. This is a separate sample, not a reconstruction
of the 2,581-issuer archive or a replacement for its frozen negative results.

## Actual evidence and reuse

Captured the issuer's [2020 earnings disclosure](https://whirlpool.mediaroom.com/2021-01-27-Whirlpool-Corporation-Delivering-on-Long-Term-Value-Creation-Targets-with-Very-Strong-Fourth-Quarter-and-Full-Year-Results)
and [2022 earnings disclosure](https://whirlpool.mediaroom.com/2023-01-30-Whirlpool-Announces-Fourth-Quarter-Results-Well-Positioned-to-Deliver-Solid-2023).
Raw HTML, response receipts, normalized facts, Parquet and DuckDB stay outside
Git. SHA-256 pins and exact table/row/year selectors identify the release.
These are unaudited earnings releases captured now, not original SEC acceptance
receipts, historic data vintages or independent security identification.

Use pandas.read_html with the existing pandas 3.0.3 / lxml 6.1.1 environment
for extraction. Existing license metadata: pandas BSD-3-Clause, lxml BSD-3-Clause;
no new third-party Python dependency. The production calculation uses the
locked pandas 2.2.3 / NumPy 2.3.5 environment and the existing
research.valuation.model._forecast unchanged. DuckDB 1.4.3 (MIT) and
PyArrow 21.0.0 (Apache-2.0) materialize private tables. No copied formula,
new optimizer, backtester, provider framework or UI.

    LEGACY_PYTHON scripts/research_runtime/extract_issuer.py CAPTURE
    RESEARCH_PYTHON -m research.data.rebuild_case CAPTURE FRESH_OUTPUT

Extraction rejects changed source bytes, year columns or labels. Calculation
rejects a changed normalized release. The historical production valuation entry
continues to require its original pinned snapshot: new releases cannot silently
replace it. A source/layout revision needs a reviewed new protocol, not a retry.

## Question and finding

Question: on this one inspected issuer, how does the unchanged operating-driver
forecast compare with holding the latest CFO-minus-capex proxy flat for FY+2?
Use the two fiscal years present in the single origin disclosure, FY2019/2020,
origin 2021-01-28 and target FY2022. This is an inspected retrospective diagnostic,
not a preregistered holdout. No parameter or issuer was selected by optimizing
this result; WHR was already named in the integration branch's prospective policy.

The resulting proxy forecast is $796.72 million versus the subsequent disclosed
$820 million; absolute error is $23.28 million. The flat proxy is $1,090 million,
with $270 million absolute error. One selected observation cannot establish
forecast reliability, a sampling interval, predictive edge or economic value.
No return, Sharpe ratio or allocation recommendation was computed.

Important definition check: the issuer's 2020 reported non-GAAP free cash flow
is not just CFO minus capital expenditure. The original release includes other
adjustments. This sample retains the explicit CFO-minus-capex proxy; it must not
be relabeled FCFF, FCFE or the issuer's non-GAAP measure. No missing financing,
tax, share-count, discount-rate or quote input is set to zero.

## Failed acquisition and vetoes

SEC Companyfacts returned HTTP403 even with identified User-Agent; Yahoo quote
preflight returned HTTP429; Stooq returned HTTP200 HTML browser verification,
not CSV. None was accepted as prices, and none is automatically retried. A first
issuer outcome URL was unavailable; the correct issuer news release was then
located and captured. No access challenge was solved or restriction bypassed.

Identity certification, corporate actions, terminal proceeds, joint market
history, a portfolio case and a calibrated return distribution remain missing.
The record carries all six action names as blocked, risk veto NO_ACTION,
valuation/inference/return-distribution BLOCKED and observed cash outcome only.
This is a useful real-data partial experiment, not the completed end-to-end
investment chain requested in the roadmap. Keep that task BLOCKED.

Local R was absent. Homebrew's full preflight required seven new dependencies
and thirteen global upgrades; installation was stopped during downloads before
any pour output. No R replication is claimed. Version/license/dependency review
is retained privately. Prefer an isolated R runtime in a later bounded task.

Engineering rejection tests use explicitly synthetic invalid inputs; actual
cash-flow arithmetic was checked separately from normalized private facts.
Scientific status remains NOT_VALIDATED irrespective of CI.

## Concurrent remote checkpoint

During this task the integration branch advanced from ff54d578 to cda18ec.
Writing paused for inspection. The remote changes concern decision/risk/statistical
contracts, historical/prospective reviews and separate validation. A scoped diff
confirmed no changes to this sample's reused valuation/model.py or pricing.py,
and no overlap with the new runtime paths. This topic stays on its own pinned
source; no unreviewed remote code is automatically merged. Runtime preflight
must continue to block the old base until separate compatibility reconciliation.
Exact-rational hand reduction for the two-observation median forecast matched
$796,719,294.0916383 with zero observed difference, tolerance $0.000001. This
verifies this arithmetic only and does not replace R/statistical validation.
