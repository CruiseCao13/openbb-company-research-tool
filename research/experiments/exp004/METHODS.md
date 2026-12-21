# EXP-004 | Frozen comparisons and replay instructions

Read PROTOCOL.md at 045d62c first. This is a retrospective diagnostic on
three surviving firms. The 2023–24 observations were already inspected.
No independent edge, independent daily quote feed or execution approval.
The original EXP-003 code and rules remain unchanged.

## Reproduce

Use Python 3.12 at the reviewed commit. SNAPSHOT is the private EXP-001
directory from the EXP-002 package. EXT contains the 17 original files
listed in sources.json. OUT must be new. Keep all three outside the repo.

    python -m pip install -r requirements-exp004.txt pytest
    python -m pytest -q validation/test_exp004.py validation/test_exp003.py tests/test_finance.py tests/test_forecast_timing.py
    python -m research.experiments.exp004 "$SNAPSHOT" "$OUT" "$EXT"
    diff -u research/experiments/exp004/results.json "$OUT/results.json"
    diff -u research/experiments/exp004/synthetic.json "$OUT/synthetic.json"

Omit EXT to run risk and synthetic checks without external sources.
To try a fresh download, run python -m research.experiments.exp004.evidence "$EXT"
with an empty directory. Mutable feeds such as the S&P index can change.
Changed digests must stop replay. Use the private capture for that case.
Only aggregates are committed. No keys or private data are used in CI.
Direct dependency pins leave transitive and platform variation possible.

## Interpretation

Each policy has a single cash balance and three fractional index positions.
The EXP-003 split-adjusted index convention includes ex-date receivables.
Whole-share sleeves in Backtesting.py do not implement simultaneous
multi-name post-fee weights. The offline ledger therefore uses SciPy
Brent's method to solve V + 0.001 sum(abs(V w - old dollars)) = pre-fill NAV.
Both buys and sells incur costs. The synthetic gap test independently solves
a sale in closed form. Opening fills assume exact contemporaneous prices,
no latency, taxes, minimum lots or impact. This is a lower bound on
implementation friction. Decisions use only data through the prior close.
The monthly eligibility mask persists while daily risk is recomputed.

The 126-day matrix must have exactly three finite synchronous return
columns, all greater than -1, with positive individual ES. Portfolios use
the canonical exact worst 5% empirical loss including fractional mass.
Joint ES projects each historical row onto actual weights. The upper
bound weights standalone ES estimates. Stress is the largest loss over
the four protocol shocks. All five limits are tested before and after
reset, tolerance 1e-10. The full allocation is rejected on failure.
The private audit records overnight additions to the prior breach set,
close marks on the previous risk window, then the effect of rolling the
window. These counts overlap. No continuous intraday observations exist.
Repeated binding-limit breaches remain a material defect. Correction at
the next open cannot protect against losses between marks.

Risk matching equalizes one estimate, not future losses, beta or realized
volatility. For each pair both arms shrink independently to the smaller
feasible metric. The capped fixed basket can hold cash. Net gap is the
sum of differences in starting wealth times equal-basket return, deviation
from full exposure, within-basket selection and negative fees. Daily mean
attribution separately splits effective exposure times basket return into
product of means and covariance (timing). This ex post identity never
sets targets. Nominal HAC intervals use lag 5 for the mean daily net
spread. The last partial day enters P&L but is excluded from forecast
scores. Brier scores condition on positive gross exposure. The empirical
126-open return distribution is descriptive. No significance from
repeated trials is claimed. Cash gains no interest.

## Sources, vintages and valuation

ALFRED graph exports include as-of dates and economic observation dates.
Use only dates strictly after a captured vintage. The 13 snapshots bound
when a value was known. They do not identify exact publication timestamps
or every revision. CPI and real output changes compare the same period
a year earlier. Credit is the Baa spread to Treasuries. Fed assets are a
liquidity proxy. None affects the trading model. Two later Vanguard 13F
files give six checks via sum of market values divided by ordinary share
counts grouped by CUSIP. Microsoft's workbook covers ex-dates and amounts.
These checks cannot validate all prices or splits. Nasdaq historical access
returned HTTP 503. No substitute was granted daily verification status.

The historical MSFT input study uses the December vintage 10-year rate,
504 sessions of price beta against the retrospective FRED S&P 500 file,
assumed equity premiums, last SEC common shares and market equity with
book debt. Share counts are stale and undiluted. FY debt, interest and
growth proxies and the 2.5% terminal assumption still limit inference.
Cash forecasts compare annual CFO minus cash capex with a flat baseline
using at least two past growth rates and consecutive available filings.
This measure differs from FCFF. NVDA lacks the chosen capex tag in these
periods. No inference about pricing error follows from the forecast tests.

## Synthetic Kelly and reuse

Two even-money bets share the same success probability. Returns are
averaged, with independent or identical outcomes. Optional 1% shocks
replace both outcomes with -5. Baselines deliberately ignore misspecification.
The constrained scenario cuts estimated p by five points and requires
positive stressed expectation. A negative wealth moment at exponent
log(.05)/log(.8) is bounded by one under the assumed mixture. A separate
peak guard sizes against a worst return of -5. No guarantee applies
outside that support. Simulations never consume portfolio or ticker data.

Reused NumPy and pandas (BSD), SciPy (BSD, root finding and regression),
statsmodels (BSD, HAC), DuckDB (MIT), Arrow (Apache-2.0) and existing
calendar and finance code. See EXP-003 METHODS.md for upstream links and
the optional Backtesting.py AGPL dependency. openpyxl 3.1.5 (MIT,
https://openpyxl.readthedocs.io/) reads the issuer workbook offline.
No new broker, forecasting framework or vendor redistribution rights.
