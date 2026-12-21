# EXP-003 | Reproduction and decision limits

Protocol 1a9b255 preceded this replay. Review results.json alongside PROTOCOL.md.
No holdout has been scored. No brokerage, paper execution, real orders or price
redistribution. The evidence gate runs before analysis and blocks all actions.
Backtesting.py only models hypothetical historical cash flows locally.

## Reproduce from repository root

Use Python 3.12 and a new output directory outside the checkout. SNAPSHOT is the
private EXP-001 directory, with manifest and validation hashes in results.json.
Any mismatched source digest stops replay. Keep row data and derived paths private.

    python -m pip install -r requirements-exp003.txt pytest
    python -m pytest -q tests/test_finance.py tests/test_forecast_timing.py validation/test_exp003.py
    python -m research.experiments.exp003 "$SNAPSHOT" "$OUT"
    diff -u research/experiments/exp003/results.json "$OUT/results.json"
    for f in "$OUT"/scenario_*.csv; do Rscript --vanilla validation/exp003.R "$f"; done

The public workflow uses the published annual aggregates and seed to regenerate
the scenario inputs. It checks quantiles and compares each bridge with a separate
base R cash-flow loop (absolute tolerance 1e-8 USD). The independent calculation
uses the same assumptions. It does not validate SEC selection, RNG, risk,
the return feed or the full private experiment. Direct dependency pins only.
Floating-point and library changes may produce diffs. Inspect before accepting.

## What was observable

DuckDB selects the last accepted annual observation per issuer, tag and period at
each exchange close. Versions preserve accession, unit, start and acceptance time.
The 605 rows include 314 repeat disclosures and eight changed amounts. Split
rescalings can cause differences. No 10-K/A rows survived. Coverage is bounded by
the archived SEC recent submissions and 14 chosen tags. No earlier press releases,
quarterly history or proof that the modern Companyfacts feed reproduces every vintage.
Fiscal years differ. Value uses annual earnings divided by a proxy capitalization
based on annual diluted average shares. Shares use the same fixed split units as
the file, including later splits after the disclosure. This normalization assumes
all split records and SEC share bases are correct. ROA uses ending assets.
Growth compares consecutive annual earnings. Monthly top-minus-bottom returns
are gross diagnostic spreads. HAC intervals are nominal. Only p-values are
Holm-adjusted. Three selected survivors and 24 months limit inference.
Relative ranks and the absolute trend rule answer different questions.

## Accounting and risk

The synthetic total-return index starts at 100. At the ex-date open, the index
includes the dividend receivable, reinvested by close. These are integer index
units, not tradable shares. No intraday stops. The OHLC range is just the envelope
of open and close. Index cash flows omit taxes, settlement lag, spreads beyond
the 10 bp friction and interest. Closing marks retain open positions as planned.
Independent cash accounting uses changes in units times opening price and
checks every marked balance against Backtesting.py. Existing positions can be
trimmed to the scaled sleeve budget, never topped up until re-entry.
Plans are computed against initial allocations, not a continuously rebalanced
portfolio. The sum of weights times nonnegative single-name ES estimates is
a conservative daily bound. Exceeding the bound's budget does not imply an
actual loss or a breach of realized portfolio ES. Limits failed in replay.

Missed upside sums the positive excess of passive positive monthly dollar P&L
over active positive P&L. Avoided downside is analogous for loss magnitudes.
These diagnostics use evolving account balances. Only signed sleeve differences
or monthly relative gains minus shortfalls reconcile exactly to the terminal gap.
This attribution and forecast-error diagnostics are post hoc. Both the prior
viewing of prices and the Nvidia concentration preclude generalization.

## Valuation

MSFT annual FCFF proxy is CFO less capex plus after-tax interest. Growth is the
median of four historical changes, extrapolated for five years. Debt includes
commercial paper and current and noncurrent term debt. Debt cost is FY2024
interest divided by average FY2023–24 debt. Book weights, 9.5% assumed equity
cost and 2.5% perpetual growth are approximations. Equity adds cash and short
investments, subtracts debt and uses annual diluted shares. No separate lease,
restricted cash, option or other claims adjustments. The resulting historical
scenario is not a target. Forecast errors compare each next annual proxy with
a flat baseline using the information at the prior filing. FY2021 lacks the
selected pretax tag at first release so only two errors are identifiable.

Triangular scenarios use min/median/max historical growth, 7.5/9.5/11.5% equity
cost and 1.5/2.5/3.5% perpetual growth. Gaussian latent correlations of -0.6,
0 and 0.6 pair growth and equity cost with common draws. Terminal growth is
independent. Correlations are assumed, rank sensitivities are descriptive,
and scenario percentiles have no calibrated coverage.

## Reuse and licensing

[Backtesting.py 0.6.5](https://github.com/kernc/backtesting.py) (AGPL-3.0)
is isolated to optional offline research. Review license compatibility before
distribution or service integration. Its event-driven broker supports next-open
fills and friction. Separate sleeves avoid custom execution code but cannot
transfer capital. No portfolio optimizer is required for the fixed rule.
[DuckDB](https://github.com/duckdb/duckdb) (MIT) and
[PyArrow](https://github.com/apache/arrow) (Apache-2.0) reuse the prior cache stack.
[SciPy](https://github.com/scipy/scipy) and [statsmodels](https://github.com/statsmodels/statsmodels)
(BSD) provide distributions, HAC and Holm. See requirements-exp002.txt for
tested versions. R runs separately. No license for underlying quotes is implied.
