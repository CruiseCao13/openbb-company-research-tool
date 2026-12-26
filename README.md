# OpenBB Company Research Tool

[Feature study](docs/feature-study.md) · [Forecast evaluation](docs/evaluation.md) · [Probability panel](docs/probabilities.md) · [Architecture](#system-architecture) · [Apple](#apple-company-analysis) · [SPY](#spy-market-analysis) · [Verification](#numerical-verification) · [Developer guide](docs/development.md)

## Overview

A Python toolkit for computing returns, risk and company valuations from dated financial data. Each return calculation records the price basis, session schedule, parameters, formula version and input digest.

The [worked study](docs/study.md) follows Apple and the SPDR S&P 500 ETF Trust over the same 250 trading intervals in 2025. It shows why reported earnings can rise while free cash flow falls, and why two implementations of historical shortfall can give different answers on identical data.

## Features

- Validate caller-supplied prices, distributions, splits and metric claims offline.
- Normalize market and filing captures with DuckDB, then store dated observations and calculation results in SQLite.
- Compare company statements, discount explicit cash flows and solve for implied growth.
- Check returns and risk against FinanceToolkit and base R. Export JSON, Markdown and SVG.
- Estimate [21-session return probabilities](docs/probabilities.md) across nine equities and SPY, including joint losses, drawdowns and sensitivity to the lookback.

## System Architecture

![Two data paths from provider captures or caller observations through validation and the financial kernel to stored snapshots, reference checks and published results](docs/figures/architecture.svg)

The [Python API](openbb_company_research_tool/__init__.py), [CLI](openbb_company_research_tool/__main__.py) and [local MCP service](openbb_company_research_tool/monitor/service.py) share calculation code. A direct request needs no database. The study adds source adapters, paired statistics and a separate presentation step.

## Mathematical Methods

Let $W_t$ be wealth with distributions reinvested, $r_t=W_t/W_{t-1}-1$, $P$ the annual observation frequency and $n$ the number of returns.

| Method | Definition and limits | Implementation |
|---|---|---|
| Returns | Log return $\ln(1+r_t)$. Total return $W_n/W_0-1$. Annualized return $(W_n/W_0)^{P/n}-1$. Requires positive levels on an explicit schedule. | [Series](research/core/math.py) |
| Corporate actions | Gross factor $s_t(C_t+D_t)/C_{t-1}$ for raw closes and cash per new share. Set split factor $s_t=1$ on split-adjusted prices. | [Wealth ledger](research/core/finance.py) |
| Risk | Annual volatility is sample standard deviation times $\sqrt P$. Drawdown is wealth relative to its running peak minus one. Sharpe uses excess returns. Sortino uses all periods for downside deviation. | [Definitions and units](docs/architecture/return-risk.md) |
| Tail loss | Daily VaR is an empirical loss quantile. Expected shortfall averages the worst tail mass, including a fractional boundary observation. | [Tail calculation](research/core/finance.py) |
| Benchmark and portfolio | Sample covariance, Pearson correlation, beta, annualized Jensen’s alpha and component volatility on aligned observations. Zero variance can leave ratios undefined. | [Paired calculations](openbb_company_research_tool/monitor/dual.py) |
| Valuation | Discount year-end FCFF at WACC or FCFE at the cost of equity. Terminal growth must be below the discount rate. Reverse valuation solves a bracketed root. | [DCF and WACC](research/core/finance.py) · [Inverse](research/core/business.py) |
| Inference | A paired t interval measures uncertainty in the mean daily return difference. Serial dependence can invalidate its coverage. | [Study](examples/study.py) |

## Installation

From the repository root, use Python 3.13 for the full example. The base wheel needs NumPy and pandas.

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install .
openbb-research doctor --json
openbb-research verify < examples/verify-returns.json
```

The last command uses a small arithmetic fixture with deliberate disagreements. To run the historical study or MCP service, install the optional dependencies and follow the [replay instructions](docs/development.md#replay-the-historical-study). The numerical reference also needs `Rscript` on PATH.

```sh
python -m pip install ".[monitor,dev]" numpy==2.3.5 pandas==2.2.3
```

## Command-Line Interface

Recreate the published figures and report from [aggregate results](examples/study.json) without downloading market data.

```sh
openbb-research charts examples/study.json --out build/figures
openbb-research report examples/study.json --out build
```

These commands read the database created by the replay. Add `--json` to request machine-readable output.

```sh
openbb-research analyze AAPL
openbb-research valuation AAPL
openbb-research analyze SPY
openbb-research market SPY --json
openbb-research risk SPY --json
openbb-research compare AAPL SPY
openbb-research verify AAPL --json
```

### Multi-company probabilities

The [historical feature study](docs/feature-study.md) asks whether market conditions, volatility, annual profitability changes and a valuation proxy improve 21-session forecasts. It measures direction and severity separately. It uses local archives and leaves the manual ledger unchanged.

The [multi-horizon study](docs/horizon-study.md) separates SPY direction, individual stock direction, relative performance and terminal downside. It tests on different issuers over five horizons and audits missing outcomes, split sensitivity and probability calibration.

Use the [manual registration and evaluation workflow](docs/evaluation.md) to freeze distributions for a dated group of companies and check them against realized outcomes. The report shows which companies were eligible, how often losses occurred in each probability bin and how forecasts compared with simple alternatives on identical observations. SPY is a reference only. No scheduler runs.

Upgrading from the legacy CLI? See the [migration notes and recovery commit](docs/archive.md#legacy-main).

The [opt-in panel](examples/probability-watchlist.json) covers AAPL, MSFT, NVDA, JPM, JNJ, CAT, KO, CVX and WHR. SPY is the benchmark. With the monitor extra installed, read a local snapshot using:

```sh
OPENBB_WATCHLIST="$PWD/examples/probability-watchlist.json" openbb-research probabilities "$SNAPSHOT"
```

See [capture, interpretation and scoring](docs/probabilities.md) for the private snapshot format, model assumptions and missing-session rules. The panel reports probabilities without recommending a trade. Its estimates are uncalibrated.

## Apple Company Analysis

The first lines of `openbb-research analyze AAPL` show the reporting period alongside the later market observation.

```text
AAPL  Apple Inc   PARTIAL · LIMITED
2025-12-31   USD 271.86   EOD   27,293,600 shares
Fiscal period   2025-09-27     Method   observed_multiples
revenue                  416,161,000,000.00 USD
income                   112,010,000,000.00 USD
fcf                       98,767,000,000.00 USD
```

### Financial performance

![Apple revenue, net income and free cash flow for fiscal years 2021 through 2025 in billions of US dollars](docs/figures/statements.svg)

In [Apple’s FY2025 10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm), filed October 31, net income rose to **USD 112.01 billion**. Operating cash flow fell by USD 6.77 billion and capital expenditure rose by USD 3.27 billion. Together they reduced free cash flow by USD 10.04 billion.

| FY2025, USD billions | Operating cash flow | Capex | Free cash flow | Cash | Identified debt |
|---|---:|---:|---:|---:|---:|
| Apple | 111.482 | 12.715 | 98.767 | 35.934 | 98.657 |

The net margin was 26.92%. Year-end multiples using annual accounts were 36.44× earnings, 54.48× book, 9.65× sales and 28.19× EBITDA on an enterprise basis. The share count dates to October 17.

### Valuation sensitivity

![Five-year equity cash-flow sensitivity in dollars per share, varying discount rates and growth assumptions](docs/figures/sensitivity.svg)

Adding net long-term borrowing to free cash flow gives a **USD 92.316 billion equity cash-flow proxy**. At 4% annual growth for five years, a 10% equity cost and 2% terminal growth, the model gives **USD 86.66 per share**. At the same discount rate, reproducing the observed equity value requires 33.94% annual growth over five years. This illustrates how strongly the result depends on the cash-flow base and assumed rates.

The [grid inputs](examples/window.json) are explicit sensitivity parameters. The filing extract lacks usable interest expense, so the example leaves company WACC and interest coverage unavailable.

## SPY Market Analysis

[SPY](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy) is the exchange-traded fund tracking the S&P 500. The calculations use fund closes and distributions. Corporate valuation is excluded.

### AAPL vs. SPY

![Price and total returns for AAPL and SPY between the last closes of 2024 and 2025](docs/figures/performance.svg)

| December 31, 2024 → December 31, 2025 | AAPL | SPY |
|---|---:|---:|
| Price return | 8.56% | 16.35% |
| Total return | 9.04% | 17.72% |
| Annualized return | 9.12% | 17.87% |
| Annualized volatility | 32.51% | 19.49% |
| Maximum drawdown | −31.07% | −18.76% |
| Sharpe ratio | 0.3175 | 0.7549 |
| Sortino ratio | 0.6465 | 1.4224 |
| Daily VaR, 95% | 3.23% | 1.66% |
| Daily expected shortfall, 95% | 4.62% | 2.79% |

![Sampled reinvested wealth and drawdown with the April 8 daily trough included](docs/figures/wealth.svg)

Both series reached their deepest drawdown on April 8. SPY’s 21-session annualized volatility peaked at 53.21% on April 24 and finished at 8.72%. Its last 21-session return was 0.54%. A daily rebalanced 50/50 portfolio had 24.44% annualized volatility before costs.

### Return distribution

![Counts of daily total returns in ten percentage bands for Apple and SPY](docs/figures/distribution.svg)

The paired mean daily return difference was −1.74 basis points, with a 95% t interval of −19.00 to 15.51 basis points. The interval includes zero. The sample uses 252 periods per year, four distributions per instrument, a zero downside target and the final three-month Treasury yield of 3.67% as a constant annual proxy.

## Numerical Verification

Python compounds a share ledger. [Base R](validation/return_risk.R) compounds adjacent gross returns. [FinanceToolkit](openbb_company_research_tool/monitor/dual.py) receives the same observations through its model functions.

![Absolute differences for SPY between Python, base R and FinanceToolkit with definition mismatches identified](docs/figures/verification.svg)

| Metric | Python | Reference | Absolute difference | Status |
|---|---:|---:|---:|---|
| SPY total return | 0.17715045 | R 0.17715045 | 4.44e−16 | MATCH |
| SPY Sharpe | 0.75492846 | R 0.75492846 | 4.00e−14 | MATCH |
| AAPL beta | 1.2550071 | Toolkit 1.2550071 | 2.22e−16 | MATCH |
| SPY Sortino | 1.4223520 | Toolkit 1.1988451 | 0.223507 | DEFINITION_MISMATCH |
| SPY expected shortfall | 0.02791986 | Toolkit 0.02748425 | 0.00043561 | DEFINITION_MISMATCH |

All 16 R comparisons met the [metric-specific tolerances](docs/architecture/return-risk.md). FinanceToolkit 2.1.4 uses negative-only sample deviation for Sortino and interpolates VaR. Its shortfall averages observations beyond that threshold. At 95% confidence with 250 returns, this kernel weights exactly 12.5 observations. See the [complete comparison](docs/study.md#verification) for both instruments.

## Python API and MCP

Recompute the center cell of the Apple grid using only the base package.

```python
import json
from pathlib import Path
from openbb_company_research_tool import dcf_path, verify_returns

study = json.loads(Path("examples/study.json").read_text())
grid = study["AAPL"]["grid"]
pv = dcf_path(grid["cash_proxy"], [0.04] * 5, 0.10, 0.02,
              cash_flow="FCFE", discount_basis="cost_of_equity",
              cash_units="nominal", rate_units="nominal")
print(round(pv["value"] / grid["shares"], 2))  # 86.66

request = json.loads(Path("examples/verify-returns.json").read_text())
print(verify_returns(request)["comparisons"]["max_drawdown"]["status"])  # MISMATCH
```

Start a local standard-input/output server with `openbb-research mcp serve`. The [SDK client](validation/monitor/client.py) launched the installed server, discovered 16 read-only tools and called all 16. Risk and verification returned results. Investment theses and forward outcomes returned `INSUFFICIENT_DATA`. [Client configuration](docs/development.md#local-mcp) uses a local process. No remote endpoint is provided.

## Repository Structure

| Path | Responsibility |
|---|---|
| [research/core](research/core) | Financial mathematics and valuation |
| [research/verification.py](research/verification.py) | Request validation, numeric tolerances and claim comparison |
| [openbb_company_research_tool](openbb_company_research_tool) | API, CLI, optional data adapters, MCP and rendering |
| [examples](examples) | Source manifest, replay code and publication inputs |
| [tests](tests) · [validation](validation) | Regression cases, independent R and client checks |
| [research-rs](research-rs) | Standalone Rust provider payload normalization |
| [docs](docs) | Study, [developer guide](docs/development.md) and [research archive](docs/archive.md) |

## Limitations

The [source manifest](examples/sources.json) identifies later captures of historical records. Revisions and missing events remain possible. Calendar checks cannot authenticate prices. `PARTIAL` denotes incomplete coverage and `LIMITED` describes source quality. Agreement between calculation engines establishes consistency only for the supplied inputs and definitions.

## License

[MIT](LICENSE) covers the software. Source datasets retain their own terms.
