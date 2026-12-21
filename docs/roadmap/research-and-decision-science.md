# Development roadmap: financial data science and decision research

**Objective:** progress from collecting real data to reproducible evidence and defensible, risk-constrained research decisions. Use mature components rather than rebuilding infrastructure. Each milestone ends in a repeatable experiment and a reviewable PR; tests alone do not establish scientific validity.

## Baseline

EXP-001 captured AAPL/MSFT/NVDA (2020–2024) with 3,774 price observations, 780 selected SEC facts and zero missing sessions against the selected calendar library. Same-upstream agreement and four corporate-action spot checks are observed. Independent quotes, full corporate actions, vintage financial history and production integration remain unresolved. The standalone deterministic preflight blocks all symbols. Read [the experiment](../../research/experiments/README.first-us-dataset.md).

## P0 — Data and independent risk (parallel)

| Milestone | Required work | Acceptance evidence |
| --- | --- | --- |
| Independent quotes | Assess upstream independence, licensing, ticker identity, currencies, venue, timestamp, OHLCV/adjustment semantics, an authorized feed. | Compare overlapping windows with recorded source/version and tolerances justified by methodology; report discrepancies and exclude unresolved cases. Do not infer independence from provider names. |
| Complete corporate actions | Preserve raw and adjusted price semantics, split ratios, ex-dates, dividend amounts, positions and cash; reuse tested return functions. | True issuer-action examples, independent arithmetic fixtures, no spurious split jump or double dividend. Distinguish price vs total return and specify reinvestment. |
| Historical financial evidence | SEC accessions, original reports and amendments, period end, accepted/available/retrieved timestamps, revisions, units, currency. Evaluate DuckDB over Parquet. | Reconstruct multiple historical cutoffs; no future filings; retain prior and conflicting versions instead of overwriting. Missing coverage remains explicit. |
| Research data contract | Versioned schema, manifest, content hashes, calendar identity, quality status, provenance, conversion logs. | Python/Rust round-trip tests and end-to-end research entry point cannot silently bypass failed evidence. |
| Data & model risk | Independent deterministic veto, provenance and age limits, uncertainty, invalid assumptions, validation and drift policy. | Missing/stale/malformed evidence and model failure produce explicit blockers; no AI override. |
| Portfolio & execution risk | Cash allowed, initial long-only unlevered policy, position and aggregate exposure, liquidity, stress, order idempotency and reconciliation, kill switch. | Boundary and adverse-scenario tests, portfolio/cash invariants and simulated failure handling. No real broker or orders. |

A report-independent negative preflight is implemented, but is not a general risk engine or a readiness certificate. Do not enable simulated orders merely because evidence parsing or a historical replay passes.

## P1 — Research, statistics and valuation

Build one canonical Python research math interface; evaluate NumPy, SciPy, Statsmodels and FinanceToolkit before writing replacements. Use R independently for selected results, definitions and tolerances, including PerformanceAnalytics when suitable.

- Descriptive statistics: return distributions, variance, correlations, missingness and diagnostics.
- Inference: confidence intervals, suitable tests, multiplicity control and effect sizes; time dependence must be addressed.
- Bayesian analysis: explicit priors/likelihoods, calibration and sensitivity; never equate heuristics with probabilities.
- DCF/relative valuation: coherent cash flows, rates, units, industry and debt/cash assumptions. Reverse DCF and simulation after deterministic verification.
- Monte Carlo and sensitivity: seeded experiments, uncertainty intervals and assumption dependence. Show where conclusions fail; avoid presenting one price as a prediction.
- Causal research: distinguish association from causal inference, articulate identifying assumptions and possible confounding. Do not claim causal effects from correlations.

**Gate:** independent numerical comparisons, hand-calculable cases, definition/version documentation, sample data provenance and reproducible outputs. Start with AAPL/MSFT/NVDA only when corresponding data checks permit the specific research question.

## P1 — Quantitative research and strict backtesting

Evaluate a mature backtesting library against time, costs, corporate actions and orders requirements; avoid installing multiple frameworks without need. Specify hypothesis, investable universe and historical membership, calendar, portfolio rules, benchmark, frequency, realistic execution time, transaction costs, slippage and liquidity. Split chronologically into training/validation and a final untouched holdout; walk-forward testing with leakage checks and robustness across regimes. Compare fairly against buy-and-hold and broad-market benchmarks. Report uncertainty, drawdown, turnover, costs, factor exposure and negative results. Never tune acceptance thresholds to obtain profitable results.

Do not claim survivorship-bias-free results without a historically accurate universe and delisted securities; small three-company evidence experiments are not representative factor tests.

## P2 — Decisions and paper execution

Only after prerequisites are independently accepted: record hypotheses, forecasts and probabilities, evidence at decision time, valuation and risk limits, alternative opportunities and opportunity cost. Include NO_ACTION and review calibration (e.g., Brier score with outcome definitions). Use virtual funds, ledger invariants, costs, reconciliation and post-decision performance attribution. Evaluate the decision process separately from its realized result. Live trading stays prohibited under current authorization.

## Operating discipline

- Keep completed components in regression coverage; reopen only on concrete new defects or changed assumptions.
- Prioritize falsification and limits; no cosmetic feature expansion. Preserve core, static evidence graphics and historical artifacts.
- Python production research, Rust engineering, R independent verification. Avoid new complexity without workload evidence.
- Review mature options with versions, license and data-use rights. Use thin adapters. Keep actual results separate from synthetic fixtures.
- Consolidate milestones in the existing PR chain; no unauthorized main merges, branch deletion, force pushes, workflow-permission changes or real-money transactions.
- Report Issue / Evidence / Hypothesis / Change / Validation / Limitations / Commit or PR. A failed experiment is a valid output. Do not turn a blocked source into PASS.
