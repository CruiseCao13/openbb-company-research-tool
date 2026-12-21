# OpenBB Company Research Tool

**Quantitative Research & Decision Science Engine**

Evidence-first US equity research, valuation and portfolio risk.

A reproducible Python research engine for testing financial hypotheses with historical market data, SEC filings and independently checked mathematics. Rust supports the original engineering/CLI workflow; R supplies independent numerical references.

> Research prototype — not a validated investment strategy or trading system.
> All decisions are **BLOCKED / NO_ACTION**; live trading is prohibited. No brokerage connection or orders.

[Architecture](docs/architecture/research-core.md) · [Decision evidence](research/DECISION.md) · [Research methods](research/experiments/exp004/METHODS.md) · [Published results](research/experiments/exp004/results.json) · [Legacy CLI](README.v5.md)

## What the system does

```mermaid
flowchart TD
  A[Historical quotes and SEC filings] --> B[Private snapshots and evidence checks]
  B --> C[Canonical Python mathematics]
  C --> D[Valuation and statistical studies]
  C --> E[Offline portfolio replay and risk]
  D --> F[Evidence and decision eligibility]
  E --> F
  F --> G[NO_ACTION]
  R[R independent calculation] -. numerical cross-check .-> C
```

| Layer | Implementation | Acceptance |
| --- | --- | --- |
| Data | Yahoo Finance, SEC EDGAR, exchange calendars, private Parquet, DuckDB | Partial; independent daily prices and full PIT history missing |
| Mathematics | Returns, drawdown, volatility, covariance, Sharpe, Sortino, empirical VaR and ES | Defined calculations tested; not model certification |
| Valuation | DCF, WACC, Monte Carlo, historical MSFT scenarios | Numerical checks; assumptions remain uncertain |
| Statistics | Rolling forecasts, four-factor study, HAC intervals, Holm correction | No demonstrated stable predictive advantage |
| Portfolio | Unified cash ledger, post-fee weights, matched exposure and joint ES | Offline replay only; passive breaches remain |
| Decision | Evidence gate and synthetic Kelly stress research | Blocked; no actionable signal |
| Execution | None | Disabled |

## Research evidence

### EXP-004 — compare strategies on like-for-like conditions

Retrospective sample: AAPL, MSFT, NVDA, 2023–2024; virtual starting capital $100,000; one-way transaction cost 0.1%. The three firms are selected survivors and the observations were inspected before this experiment.

| Comparison | Active | Control | Terminal difference |
| --- | ---: | ---: | ---: |
| Equal capital exposure | +49.48% | +41.15% | +$8,325 |
| Equal estimated joint ES | +48.07% | +41.66% | +$6,408 |
| Independently capped portfolios | +50.93% | +55.86% | −$4,928 |

All three nominal HAC 95% intervals for the mean daily spread contain zero. No stable edge has been established. The active policy has **0 post-rebalance breaches but 248 close-update breach days in 502 sessions**. The lower-friction fractional index replay is not a whole-share executable strategy.

### EXP-001 to EXP-003 — data, forecasts and valuation

![Historical price drawdowns for AAPL, MSFT and NVDA, 2020–2024.](docs/assets/experiment-001.png)

- 3,774 historical price observations, matched to a calendar implementation; daily prices are not independently verified. Yahoo and yfinance agreement is not independent price confirmation.
- Company filings are filtered by SEC acceptance time, not just period-end dates; this is not a full vintage point-in-time database.
- Data details: [first dataset notes](research/experiments/README.first-us-dataset.md), [filing availability figure](docs/assets/research-architecture.png), [dividend timing figure](docs/assets/risk-preflight.png).
- Earlier momentum forecasts did not establish a reliable advantage. DCF and Monte Carlo arithmetic was separately checked in R; correct arithmetic is not proof of fair value.
- EXP-004 adds six quarter-end price checks, twenty Microsoft dividend checks and 13 macroeconomic snapshots. These are partial corroboration, not full daily market validation.

## Run the research core

From the repository root, use Python 3.12. Status reads committed aggregate evidence only; it is not a live market report.

```bash
python -m research status
python -m pip install -r requirements-exp004.txt pytest
python -m pytest -q tests/test_research_entrypoint.py validation/test_exp004.py validation/test_exp003.py tests/test_finance.py tests/test_forecast_timing.py
```

Reproduce the full experiment with the original **private** EXP-001 snapshot and EXP-004 external capture. Supply directories outside the checkout and a new output directory:

```bash
python -m research replay --snapshot "$SNAPSHOT" --external "$EXTERNAL" --output "$OUT" --verify
# Use a different new output directory for assessment.
python -m research assess --snapshot "$SNAPSHOT" --external "$EXTERNAL" --output "$ASSESS" --review-risk
```

Verification compares both aggregate JSON outputs byte-for-byte with the committed results. Original data is not included in this repository; do not redistribute third-party quote data or private files. Versions, assumptions and replay limits are in [METHODS.md](research/experiments/exp004/METHODS.md). A public test run is not the full private replay.

## Repository layout

```text
research/
  __main__.py         Unified offline research entry
  core/
    math.py          Canonical returns and drawdown calculations
    finance.py       Risk, total wealth, valuation mathematics
    evidence.py      Negative eligibility gate
  experiments/       Frozen protocols, evidence and replay implementations
providers/           Data adapters and legacy provider compatibility
validation/          Independent R references and research tests
research-rs/         Original Rust engineering and legacy report workflow
tests/               Regression and entry-point tests
docs/architecture/   Contracts, component ownership and retirement plan
```

The older imports and CLI remain compatible; existing experiments continue to use their original protocol. A-share generated showcase reports are retired from the active checkout; historical artifacts are archived by commit. A-share adapters, UI/report expansion and AI report scoring are outside the new research roadmap. See the [scope and migration decision](docs/architecture/research-core.md).

## Next acceptance gates

1. Reconcile independent daily US equity prices, corporate actions and total returns.
2. Improve historical financial and macro vintages and provenance.
3. Establish risk buffers and evaluate passive breaches under predeclared protocols.
4. Test generalization with genuinely unseen observations and stronger benchmarks.
5. Validate decision quality and paper execution before any execution-related extension.

The original [decision gate](research/decision_gate.py) now imports the shared evidence implementation. Read the [research roadmap](docs/roadmap/research-and-decision-science.md) for remaining acceptance gates.

No positive investment claim is implied by successful software tests. See [AGENTS.md](AGENTS.md) for the reuse-first research rules.
