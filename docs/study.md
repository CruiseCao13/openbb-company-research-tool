# Apple and SPY | 2025

2024-12-31 through 2025-12-31 · 250 close-to-close observations · USD · package 5.0.0 · formulas 1.0.0

## Apple filings

USD billions. Capital expenditure is a positive cash outlay. Debt includes commercial paper.

| Fiscal end | Filed | Revenue | Net income | CFO | Capex | FCF | Cash | Debt |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 2021-09-25 | 2021-10-29 | 365.817 | 94.680 | 104.038 | 11.085 | 92.953 | 34.940 | 124.719 |
| 2022-09-24 | 2022-10-28 | 394.328 | 99.803 | 122.151 | 10.708 | 111.443 | 23.646 | 120.069 |
| 2023-09-30 | 2023-11-03 | 383.285 | 96.995 | 110.543 | 10.959 | 99.584 | 29.965 | 111.088 |
| 2024-09-28 | 2024-11-01 | 391.035 | 93.736 | 118.254 | 9.447 | 108.807 | 29.943 | 106.629 |
| 2025-09-27 | 2025-10-31 | 416.161 | 112.010 | 111.482 | 12.715 | 98.767 | 35.934 | 98.657 |

FY2025 operating margin was 31.97% and net margin was 26.92%. At year-end, market capitalization was approximately USD 4,017.10 billion and enterprise value was USD 4,079.82 billion, using 14,776,353,000 shares as of 2025-10-17. P/E was 36.44×, P/B 54.48×, P/S 9.65× and EV/EBITDA 28.19×.

## Conditional equity valuation

Cash flow after capex plus USD 4.481 billion issued less USD 10.932 billion repaid gives an equity proxy of USD 92.316 billion. Only long-term borrowing flows are included. The capture lacks a usable interest expense field. No company WACC was estimated.

USD per share by nominal cost of equity and annual growth over five years. The terminal growth assumption is 2%. The last column solves for growth at the observed equity value.

| Cost | −2% | 0% | 4% | 8% | 12% | Implied growth |
|---:|---:|---:|---:|---:|---:|---:|
| 8% | 88.90 | 97.23 | 115.88 | 137.45 | 162.27 | 25.18% |
| 9% | 76.44 | 83.47 | 99.18 | 117.32 | 138.19 | 29.75% |
| 10% | 67.09 | 73.14 | 86.66 | 102.25 | 120.15 | 33.94% |
| 11% | 59.82 | 65.11 | 76.93 | 90.54 | 106.15 | 37.85% |
| 12% | 53.99 | 58.68 | 69.14 | 81.18 | 94.96 | 41.53% |

## Matched daily returns

The benchmark is the SPY fund. Prices exclude distributions. Total returns reinvest at the ex-date close. Annualization uses 252 periods and a constant 3.67% annual yield proxy. Sortino uses a zero target. Tail measures are positive daily losses at 95% confidence.

| Metric | AAPL | SPY |
|---|---:|---:|
| Price return | 8.56% | 16.35% |
| Total return | 9.04% | 17.72% |
| Annualized return | 9.12% | 17.87% |
| Volatility | 32.51% | 19.49% |
| Max drawdown | -31.07% | -18.76% |
| Sharpe | 0.3175 | 0.7549 |
| Sortino | 0.6465 | 1.4224 |
| VaR | 3.23% | 1.66% |
| Expected shortfall | 4.62% | 2.79% |

AAPL ended with a 21-session return of -3.97% and annualized volatility of 10.58%. Rolling volatility peaked at 79.87% on 2025-05-02.

SPY ended with a 21-session return of 0.54% and annualized volatility of 8.72%. Rolling volatility peaked at 53.21% on 2025-04-24.

A portfolio rebalanced daily to equal weights had 24.44% annualized volatility before costs. The paired mean daily return difference (AAPL less SPY) was -0.0174%, with a 95% t interval of -0.1900% to 0.1551% and a two-sided p-value of 0.8425. Serial dependence or volatility clustering can distort this interval.

## Verification

Python 3.13.2 · R 4.6.2 · FinanceToolkit 2.1.4. Differences below are primary minus reference in unrounded decimal units. A dash means no R comparison.

| Asset | Metric | Python | R difference | R status | Toolkit difference | Toolkit status |
|---|---|---:|---:|---|---:|---|
| AAPL | alpha | -0.081411122 | — | — | 5.551e-17 | MATCH |
| AAPL | annualized_return | 0.091201112 | -3.053e-16 | MATCH | -3.053e-16 | MATCH |
| AAPL | beta | 1.2550071 | — | — | 2.220e-16 | MATCH |
| AAPL | correlation | 0.75226565 | — | — | 0.000e+00 | MATCH |
| AAPL | covariance | 0.00018911125 | — | — | 0.000e+00 | MATCH |
| AAPL | expected_shortfall | 0.046209282 | 6.939e-18 | MATCH | 5.365e-04 | DEFINITION_MISMATCH |
| AAPL | max_drawdown | -0.3107206 | -2.220e-16 | MATCH | -2.220e-16 | MATCH |
| AAPL | risk_contribution | 0.15684142 | — | — | 0.000e+00 | MATCH |
| AAPL | sharpe | 0.31748449 | -2.159e-14 | MATCH | 3.830e-15 | MATCH |
| AAPL | sortino | 0.64645572 | 2.220e-15 | MATCH | 5.953e-02 | DEFINITION_MISMATCH |
| AAPL | total_return | 0.090445509 | -2.220e-16 | MATCH | -2.220e-16 | MATCH |
| AAPL | var | 0.032259441 | 0.000e+00 | MATCH | 1.546e-04 | DEFINITION_MISMATCH |
| AAPL | volatility | 0.3250954 | -1.110e-16 | MATCH | -5.551e-17 | MATCH |
| SPY | alpha | 0 | — | — | -2.824e-17 | MATCH |
| SPY | annualized_return | 0.17868737 | 4.718e-16 | MATCH | 4.718e-16 | MATCH |
| SPY | beta | 1 | — | — | 2.220e-16 | MATCH |
| SPY | correlation | 1 | — | — | 0.000e+00 | MATCH |
| SPY | covariance | 0.0001506854 | — | — | 0.000e+00 | MATCH |
| SPY | expected_shortfall | 0.027919863 | 2.429e-17 | MATCH | 4.356e-04 | DEFINITION_MISMATCH |
| SPY | max_drawdown | -0.1875532 | -3.331e-16 | MATCH | -3.331e-16 | MATCH |
| SPY | risk_contribution | 0.097432953 | — | — | -1.388e-17 | MATCH |
| SPY | sharpe | 0.75492846 | -3.997e-14 | MATCH | -1.887e-15 | MATCH |
| SPY | sortino | 1.422352 | -4.441e-15 | MATCH | 2.235e-01 | DEFINITION_MISMATCH |
| SPY | total_return | 0.17715045 | 4.441e-16 | MATCH | 4.441e-16 | MATCH |
| SPY | var | 0.016593989 | -1.110e-16 | MATCH | 9.165e-05 | DEFINITION_MISMATCH |
| SPY | volatility | 0.19486591 | -2.220e-16 | MATCH | -5.551e-17 | MATCH |

SPY compared with itself is a control. The second risk contribution in that control refers to a split of one instrument. The AAPL row uses AAPL and SPY at equal weights. Toolkit uses negative-only deviation, interpolated VaR and a threshold tail average.

## Sources and limits

Yahoo Finance and Treasury series from the pinned market archive, with SEC Companyfacts from the XBRL archive. See the file hashes in examples/sources.json, assumptions in examples/window.json and per-instrument input digests in examples/study.json. The historical capture may contain revisions. The market series has a single upstream. Apple's share count is lagged and SPY event coverage is missing. All equity scenarios are sensitivities. No corporate valuation is applied to the ETF.
