# Retrospective replication, 2015–19

The questions in expansion.md were recorded before the new labels were paired.
The five origin manifests in 95eee65 precede scoring. All figures below use
a separate release. No pooling with the prior seven issuers or the prospective
register. See retrospective.json for counts, costs, turnover and probability bins.

## Selection and cash forecasting

Original reports admitted 30,609 annual records from 3,866 issuers. There were
1,811 forecasts and 1,679 complete pairs from 578 issuers. Missing or ambiguous
full years account for 31 exclusions and incomplete inputs for 101. The two-year
operating model reduced mean absolute dollar error from $372.0m to $325.1m.
The improvement in absolute error scaled by starting cash was 0.0131, with
issuer-resampling percentiles of -0.3183 and 0.2473. The equal-issuer estimate
was -0.0496. Removing the two largest gains gave -0.0319. Each of 2017, 2018
and 2019 was negative. The pooled descriptive hurdle passed, but the advantage
did not persist across weightings and years. The proxy excludes financing flows.

## Portfolio diagnostics

From 1,226 issuer-dates on 248 issuers, 53 records on 15 issuers were sealed.
Only one supported both valuation paths. Another 51 supported FCFE alone and
one supported FCFF alone. The operating forecast is tested separately. The
existing five-year DCF extrapolates starting claim cash flow using revenue
growth and a 2% terminal assumption. This does not validate the economic
inputs or their mapping to future cash generation.

Three records were quarantined for held-period return disagreements. Fifty
remain from 14 issuers on 16 dates. Equal-origin mean net change over 21
sessions was -0.460% for buy, -0.189% for both hold and wait, -0.063% for
reduce, +0.063% for sell and -0.162% for the market alternative. That alternative
adds a 10% market sleeve to the existing equity holding. The six actions share
the same outcome path. None was executable. Forty-seven buys exceeded a hard
budget. Nine of 45 holds within hard limits later exceeded the 0.5% daily stock
loss contribution threshold, five near an 8-K filing. Disclosure timing alone
does not establish causation. Expected shortfall is not a guaranteed loss cap.

Scenario stock-loss Brier error was 0.24389 versus 0.25 for a 50% probability.
There were 30 losses. The illustrative independent Beta(1,1) update gives
a 0.596 posterior mean. Dependence across dates and names invalidates an
independent-trials precision claim.

Only 29 records from eight issuers on nine dates enter the expanding annual
comparison. The model using trailing volatility scored 0.25066. Adding
illiquidity scored 0.26566, valuation gap 0.25955, activity 0.25197 and the
reporting manager's change in shares 0.24922. All four equal-date HAC intervals
include zero. No Holm-adjusted p-value is below 0.05. Power is limited and
there is no untouched validation sample.

## Checks and limits

Base R 4.6.2 reconstructed forecast histories and paired errors, 54 DCF and
54 inverse equations, 106 daily VaR and ES windows, 300 drifting books with
costs and loss contributions, and the Brier arithmetic from Python predictions.
The relative tolerance was 1e-10 with a unit absolute scale floor, 1e-8 for
inverse residuals. The R code did not independently acquire prices, refit
classifiers or certify probabilities. The Python implementation reuses the
pinned requirements-review.txt stack and the existing decision code. No
additional statistical package was needed. Scikit-learn fits the standardized
models, SciPy supplies beta intervals, statsmodels supplies HAC and Holm.
R is GPL-2.0-or-later from CRAN, used without add-on packages for independent
checks in place of another calculation in the production interpreter.

Strict admission remains zero. A current ticker universe, selected managers,
unobserved amendments, quote provenance and unavailable exit settlements limit
every comparison. No protocol change, trading authority or performance claim.
NO_ACTION.

## Engineering checks

Run from the topic checkout with the isolated environment on PATH and the
reviewed kernel in the integration sibling. Local checks on this release
included the following commands.

    PYTHONPATH=../integration:scripts/research_runtime python -P -m pytest -q validation/test_expansion.py validation/test_worker.py validation/test_runtime.py validation/test_risk.py validation/test_decision.py tests/test_finance.py ../integration/validation/test_review_risk.py
    python -m pytest -q validation/test_rebuild_case.py validation/test_decision.py validation/test_worker.py validation/test_runtime.py
    cargo fmt --manifest-path research-rs/Cargo.toml --all -- --check
    cargo test --offline --locked -j 2 --manifest-path research-rs/Cargo.toml

The two overlapping Python selections passed 45 and 19 tests respectively.
The Rust suite passed 210 tests. Local early failures included a reserved SQL
alias, a test expectation with an incorrect two-date average and an unpinned
kernel import. The incident test covers both a missing time feed and a notice
inside a window. State tests exercise restart, backoff, concurrency and
rejection of changed evidence. Raw filings, private positions and issuer
outcomes are excluded from public CI.
