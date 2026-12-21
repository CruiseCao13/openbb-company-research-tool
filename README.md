# OpenBB Company Research Tool

**Quantitative Research & Decision Science Engine**

An evidence-driven financial research project for reproducible market data, statistical analysis, company valuation, systematic backtesting, risk management, and investment decision evaluation.

**The objective is better decisions under uncertainty — not a higher historical return, more AI-generated reports, or a more complex interface.**

[Research experiment](research/experiments/README.first-us-dataset.md) · [Technical roadmap](docs/roadmap/research-and-decision-science.md) · [Engineering standards](AGENTS.md) · [CI](https://github.com/CruiseCao13/openbb-company-research-tool/actions)

![Research architecture: financial data, Python mathematics, Rust orchestration, risk preflight and planned independent R validation](docs/assets/research-architecture.png)

## What exists today

| Component | Status | Evidence / scope |
| --- | --- | --- |
| Data providers & provenance | Implemented, limited coverage | Actual-provider identification, fallback and history contracts; US experiment uses Yahoo, not an independent OpenBB quote feed. |
| Mathematical research core | Partial | Shared Python return and drawdown calculations; legacy compatibility retained. |
| Reproducible financial snapshots | Demonstrated | Private source-response snapshots, Parquet, SHA-256, offline replay. |
| Exchange calendar validation | Demonstrated, limited | Fixed-window library comparison; Nasdaq official calendar not independently certified. |
| Financial filing availability | Partial | SEC acceptance-time filtering for selected facts, not a complete historical vintage database. |
| Independent risk preflight | Implemented for EXP-001 | Deterministic `BLOCKED / NO_ACTION` with individual blockers. Not a portfolio or execution risk engine. |
| Independent quotes & total returns | Blocked | Independent feed returned no comparable quotes; complete action reconciliation not yet verified. |
| Valuation, statistical research, backtesting | Planned | No certified investment prediction, performance or strategy advantage. |
| Paper trading / live trading | Not available | Paper execution requires later independent gates; live trading is prohibited. |

## First real-data experiment

**EXP-001 — Apple, Microsoft, NVIDIA | January 2020 – December 2024**

![Actual EXP-001 aggregate results: 3,774 daily price rows, 780 selected SEC fact rows, zero missing library sessions](docs/assets/experiment-001.png)

| Symbol | Daily observations | Expected library sessions | SEC fact rows |
| --- | ---: | ---: | ---: |
| AAPL | 1,258 | 1,258 | 417 |
| MSFT | 1,258 | 1,258 | 188 |
| NVDA | 1,258 | 1,258 | 175 |

- Public Yahoo chart responses and yfinance SDK rows agreed within stated tolerance; **they are one upstream, not independent price confirmation**.
- Four selected issuer corporate-action spot checks matched. Full split/dividend/total-return reconciliation remains pending.
- SEC EDGAR filings and selected XBRL facts were filtered by known acceptance time. This is not a full vintage point-in-time database.
- Six Parquet outputs and the validation report reproduced byte-for-byte in the tested environment.
- The independent Nasdaq quote probe returned zero comparable rows. No verified backtest or investment decision follows from this dataset.

The interval is deliberately fixed, not the most recent rolling five years. Exchange Calendars 4.11.1 resolves XNAS to XNYS; agreement measures coverage against that library schedule only. Raw market data is kept outside the public repository; the [experiment documentation](research/experiments/README.first-us-dataset.md) contains methodology, aggregate results and hashes.

## Risk before decisions

![Risk preflight: observed evidence and unresolved prerequisites result in no action](docs/assets/risk-preflight.png)

The standalone [research preflight](research/decision_gate.py) records checks, blockers, input digests and policy version. It does not take orders or generate investment recommendations. All three EXP-001 symbols currently remain blocked. Future deterministic risk rules must have veto authority over AI commentary and strategy proposals.

## Reproduce the experiment

Python 3.11+ recommended. In an isolated environment:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-research.txt

# Capture from live public sources into a NEW private directory.
python research/experiments/first_us_dataset.py \
  --out /path/to/private/snapshot \
  --user-agent "Your research project contact@example.com"

# Rebuild from the captured bytes, with no network requests.
python research/experiments/first_us_dataset.py \
  --out /path/to/private/snapshot --replay
```

Replace the sample user agent with an accurate contact for SEC fair access; respect provider terms and limits. A live capture can change or fail. Replay verifies captured hashes and recorded package versions, and writes machine-readable evidence including `validation.json` and `decision_gate.json`.

## Existing CLI

The Rust CLI and Python providers remain available. Existing report and chart generation is retained for compatibility, but its expansion is frozen.

```bash
cargo run --manifest-path research-rs/Cargo.toml -p research-rs -- --help
cargo run --manifest-path research-rs/Cargo.toml -p research-rs -- doctor
cargo run --manifest-path research-rs/Cargo.toml -p research-rs -- run AAPL \
  --ai local --run-id demo_aapl_local
```

The legacy CLI run is not equivalent to EXP-001 replay or a verified decision. Provider capabilities vary by market. Optional A-share dependencies: `requirements-providers.txt`. See the [previous v5 usage guide](https://github.com/CruiseCao13/openbb-company-research-tool/blob/5a74ca478305b107d8d2b8f5bc2050597d43e3d7/README.md) for existing reports, provider labels, and external AI provenance.

## Development roadmap

| Priority | Next milestone | Acceptance |
| --- | --- | --- |
| P0 | Independent price & corporate-action reconciliation | Different upstreams; conflict resolution; fail closed on unknowns |
| P0 | Total-return & point-in-time storage | Split/dividend fixtures, historical availability and revisions; Parquet/DuckDB |
| P0 | Independent risk management | Data/model/portfolio/execution limits, auditable vetoes and no-action |
| P1 | Statistical & valuation research | DCF, Monte Carlo, sensitivity, independent Python/R verification |
| P1 | Factor research & strict backtesting | Chronological holdout, costs, benchmark and robustness evidence |
| P2 | Decision journal & paper simulation | Virtual funds only, reconciliation, calibrated forecasts and review |

Read the [detailed development and acceptance criteria](docs/roadmap/research-and-decision-science.md). No phase is complete just because CI passes; acceptance is based on the quality of evidence and reproducible experiments, not profitability.

## Engineering principles

- **Python:** canonical research computation; reuse mature scientific libraries.
- **Rust:** existing CLI, orchestration, contracts, audit and measured performance work.
- **R:** planned independent statistical checks, not a duplicate production engine.
- **AI:** bounded interpretation only; no authority over source facts, math or risk gates.
- **Review:** deterministic tests, independent references, known limitations and negative results.

See [AGENTS.md](AGENTS.md) for mandatory reuse review, risk policy and testing requirements. The three documentation graphics can be reproduced with `python docs/assets/render_research_figures.py` (Matplotlib). They show aggregate experiment evidence and the proposed architecture, not stock performance.

## Disclaimer

Independent personal research software under active development. Not affiliated with the OpenBB project or a licensed investment adviser. No investment recommendation, validated strategy performance, broker integration, or live trading capability is claimed. Verify data and assumptions independently; vendor data access and redistribution are subject to applicable terms.
