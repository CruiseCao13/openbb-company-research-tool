# EXP-002 | Reinvested returns, downside risk and Microsoft enterprise value

## Replay

Use CPython 3.12 in a clean environment and base R 4.5.0. The original private
EXP-001 snapshot is required, including validation.json (SHA-256 digests in
results.json). Do not redistribute vendor data. From the repository root:

    python -m pip install -r requirements-exp002.txt pytest
    python -m pytest -q tests/test_finance.py
    python -m research.experiments.exp002 /path/to/first-us-snapshot-2020-2024 /tmp/new-run
    Rscript --vanilla validation/exp002.R /tmp/new-run
    python validation/compare_exp002.py /tmp/new-run

Use an unused output path. Tests use synthetic cases. Real results and R references
are adjacent. The CSV inputs, DuckDB-readable Parquet and 20,000 draws stay private.
Direct versions are pinned. No transitive lock or guarantee across platforms.
Existing CI runs the synthetic Python tests. Full replay and R checks ran separately.

## Questions, assumptions and failure conditions

1. Does reinvesting distributions at the event close reproduce the vendor's
adjusted series exactly? No. Daily differences reached 0.642, 1.056 and 0.334 bp
for AAPL, MSFT and NVDA. No cause assigned. These are two conventions from a single
upstream, Yahoo via yfinance 0.2.66. Use 2020–2024 closes on the vendor's split
basis, dividends on that basis and fractional shares. One dollar invested at
first close. At subsequent closes shares multiply by (1 + dividend / close).
Only raw, unadjusted inputs also multiply shares by the split factor (zero
means no event). Dividends are per post-split share. This models ex-date
reinvestment with immediate cash, no taxes or costs. Actual payment and DRIP
fills can differ. Do not add dividends to adjusted close. Exact calendar
match required (XNAS alias XNYS). Missing, changed or invalid inputs fail.
2. What did downside risk look like? 1,257 daily arithmetic returns per asset.
Sample variance and covariance, annualization 252, zero risk-free rate and MAR,
Sharpe = sqrt(252) mean / sample SD, Sortino uses all-period downside RMS.
Drawdown is wealth / running high minus one. Daily VaR95 uses inverse empirical
CDF of losses. ES95 averages exactly the worst 5% mass with fractional boundary.
Portfolio resets daily to 25% each plus zero-yield cash. ES 3.578% exceeds
illustrative 3% limit. A hypothetical simultaneous -20%, -20%, -40% shock
loses 20%. The 30% position cap is illustrative. Liquidity, opportunity cost
and model validity lack independent clearance. All decisions remain NO_ACTION.
3. Is the baseline DCF sensitive to terminal assumptions? Yes: discounted
terminal value supplies 75.37% of central EV. [Microsoft FY2024 10-K](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm),
accession 0000950170-24-087843, five USD Company Facts for July 2023–June 2024,
matched to SEC acceptance before 2024-12-31 NY cutoff. One filing cohort only.
The model is a retrospective FY2024-end illustration, unavailable at fiscal year end.
Approximate FCFF = CFO - PP&E purchases + interest expense × (1 - effective tax).
Interest expense approximates cash interest, the effective tax rate proxies for
marginal tax, and no normalization for acquisitions, stock compensation or unusual
working capital is made. EV excludes the equity bridge and per-share pricing.
4. All forward inputs are illustrative. WACC = 90% cost of equity + 10% × 5%
debt cost × (1 - tax). Five annual year-end cash flows grow from the proxy at g.
Discount each at WACC. Discount year-five terminal value FCF5 × (1+t)/(WACC-t)
back five years. Require WACC > t. Low/central/high use g=2/7/12%, cost of
equity=11.5/9.5/7.5%, t=1.5/2.5/3.5%. The grid varies WACC and t at 7% growth.
NumPy seed 20241231, independent triangular draws over each parameter's
minimum/mode/maximum. Quantiles are conditional model outputs. They have no
estimated real-world coverage probability. Parameter dependence is unmodeled.
5. Does 126-session momentum predict returns better than a rolling mean?
At t fit OLS with intercept on 504 available pairs ending at origin t-2,
predict close t+1 to close t+2. Compare squared errors over 625 origins.
Negative mean differences favor momentum. HAC lag 5, nominal 95% intervals
include zero for Apple and NVIDIA. Microsoft's interval is positive. No robust
advantage. Beta(1,1) update for a lower-error day is descriptive under an
unrealistic IID assumption. No multiple-testing correction, causal interpretation,
untouched final holdout, historical universe, benchmark ETF or trading simulation.
Selected surviving firms and observed historical data preclude strategy certification.

## Independent checks and reuse

Base R computes returns directly from cash and prices, drawdown on log-compounded
wealth, ES via threshold excess, and DCF via a cash-flow loop. All 49 values
matched (relative tolerance 1e-10, absolute 1e-12, max difference scaled by
max(1, abs(reference)) 7.77e-15). All 20,000 shared draws passed EV comparison.
R checks calculations on common inputs, not source authenticity, priors or RNG.
Only Python fixtures exercise raw split processing. Forecast inference and the
stress policy did not undergo R verification.

Reused scripts/research_math.py for drawdown and Sortino. Legacy CAGR-based
Sharpe is incompatible with this arithmetic definition and remains isolated.
[NumPy](https://github.com/numpy/numpy), [pandas](https://github.com/pandas-dev/pandas),
[SciPy](https://github.com/scipy/scipy) and [statsmodels](https://github.com/statsmodels/statsmodels)
(BSD) supply vectorization, random sampling, distributions, OLS and HAC.
[DuckDB](https://github.com/duckdb/duckdb) (MIT) queries local Parquet through
[Arrow](https://github.com/apache/arrow) (Apache-2.0). Existing calendar and SEC
adapters are reused. R (GPL, separate runtime) uses no add-on packages.
Project-specific choices are timing, adjustment rules, scenario assumptions,
negative eligibility checks and cross-language validation. Revalidate on version
changes. Do not infer financial data redistribution rights from software licenses.
