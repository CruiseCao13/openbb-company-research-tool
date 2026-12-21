# OpenBB Company Research Tool

Evidence-first US equity research, statistical modelling, valuation and portfolio risk.

**Current main release:** the original Rust CLI runs Python providers and produces company research reports. The integrated research core described below is a development preview, not yet merged into main.

[Integrated research PR #8](https://github.com/CruiseCao13/openbb-company-research-tool/pull/8) · [Research architecture](https://github.com/CruiseCao13/openbb-company-research-tool/blob/33399855b2651903c4ccec84c4cf9a9c85581ae6/docs/architecture/research-core.md) · [Research methods](https://github.com/CruiseCao13/openbb-company-research-tool/blob/33399855b2651903c4ccec84c4cf9a9c85581ae6/research/experiments/exp004/METHODS.md) · [Published results](https://github.com/CruiseCao13/openbb-company-research-tool/blob/33399855b2651903c4ccec84c4cf9a9c85581ae6/research/experiments/exp004/results.json)

> Research only. No demonstrated stable investment advantage; no broker connection or execution. Current research decision: **NO_ACTION**.

## Development preview: the research core

```mermaid
flowchart TD
  A[Market data and SEC disclosures] --> B[Private snapshots and evidence checks]
  B --> C[Python financial mathematics]
  C --> D[Statistical research and DCF]
  C --> E[Portfolio replay and risk]
  D --> F[Decision eligibility]
  E --> F
  F --> G[NO_ACTION]
  R[R independent math checks] -.-> C
```

| Capability | Development status |
| --- | --- |
| Data and source provenance | Partial; independent daily price reconciliation missing |
| Financial mathematics | Canonical Python core with regression tests |
| Valuation | DCF and Monte Carlo with independent numerical checks; assumptions uncertain |
| Portfolio research | Offline unified ledger and matched benchmark comparisons |
| Risk and decision | Negative gate; passive risk breaches and independent prospective validation unresolved |
| Trading | Not implemented or authorized |

## Historical research, not performance promises

![Sample price drawdowns, 2020–2024, for AAPL, MSFT, and NVDA.](docs/assets/experiment-001.png)

Three selected US equities, 2020–2024: 3,774 daily observations; calendar coverage matched the library but daily prices lack full independent verification.

The EXP-004 retrospective 2023–2024 experiment used virtual capital of $100,000, with 0.1% one-way cost:

| Comparison | Active | Control |
| --- | ---: | ---: |
| Matched capital exposure | +49.48% | +41.15% |
| Matched estimated joint ES | +48.07% | +41.66% |
| Independently capped portfolios | +50.93% | +55.86% |

All three mean daily spread HAC 95% intervals contain zero. In the active ledger, zero post-rebalance violations coexist with 248 close-update breach days over 502 sessions. No stable investment advantage or continuous risk control has been established.

## Run the current release

From the repository root:

```bash
cargo build --manifest-path research-rs/Cargo.toml --bin research-rs
research-rs/target/debug/research-rs --help
```

The new Python research entry (`python -m research status` and `python -m research replay`) is available **only on the integration branch** pending review and CI. See its [README](https://github.com/CruiseCao13/openbb-company-research-tool/blob/33399855b2651903c4ccec84c4cf9a9c85581ae6/README.md) for environment and private snapshot reproduction instructions.

## Research direction

Focus on US equities and ETFs, independent data verification, scientific models, portfolio risk and decision quality. Freeze new A-share, report/PDF, dashboard and AI report-scoring development. Preserve existing evidence and legacy compatibility while retiring redundant modules only after dependency review.

No private market-data snapshot is published in this repository. Successful software tests do not establish investment merit.
