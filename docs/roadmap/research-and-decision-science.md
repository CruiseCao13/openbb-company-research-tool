# Financial computation and independent verification

Use [the ordered queue](kernel-queue.json) as the current backlog. Resolve a reproducible correctness defect before adding an interface. Complete one usable path at a time.

| Priority | Deliverable | Required evidence |
| --- | --- | --- |
| P0 | [Inventory and dependency audit](../architecture/kernel-audit.md), offline boundaries, canonical definitions, installable package | Reproduction of the old defect, clean imports without private data, wheel run outside the repository, edge cases and definition checks |
| P1 | [Financial Return & Risk Verification](../architecture/return-risk.md), then valuation and provenance | Input checks, numerical diagnostics, Python/CLI parity and independent recalculation. Retain missing or invalid observations as explicit failures. |
| P2 | Authenticated remote MCP, probability and conditional Kelly calculations, constrained portfolio mathematics | Bounded tools and inputs, documented probability origin, independently verified assumptions, convergence and infeasibility reporting |
| P3 | REST clients, measured performance and downstream evaluation | Documented use cases, accuracy, reproducibility, benchmark and resource budget |

Keep the earlier experiments for replay. Freeze autonomous prediction, action selection, signal generation, mass collection without a calculation requirement, paper execution, broker access, AI reports, PDF and UI expansion. Reuse scientific libraries after reviewing definitions, license, version, alternatives and reproducibility. The external caller owns any interpretation or investment judgment.

The approved [monitor integration](../architecture/research-monitor.md) adds local stdio MCP, configured company observations, SQLite history and an opt-in external judgment ledger. Prioritize missing disclosures, share classes and event evidence before expansion. Its acquisition daemon and developer recovery scheduler have separate roles. The latter may restart an interrupted process when monitoring is enabled. Preserve intentional stops.

## Local recovery

The POSIX development helper uses the same Git lock and one-hour lease format as the historical runtime. Point all writers at the **same private state directory outside Git**. The helper reads a declarative queue and records checkpoints. It has no command executor. A scheduled development session performs the work. Never call the old research drain from the new queue.

```sh
python maintenance/kernel_queue.py brief --state ../state
```

1. The local scheduler is the hourly recovery entry. Check the current project, disk, Git worktrees, PR heads, CI, and pending checkpoints. Claim with `claim --state ../state`. A live competing lease or under 8 GiB free blocks the claim. Keep the returned owner private in `RESEARCH_OWNER`. Renew with `renew` before 45 minutes and `release` in cleanup. Use the same `--state` for every command.
2. Select `brief`'s next eligible task. Check for changed upstream work, unresolved diffs or review requests before writing. Recover only the matching branch and checkpoint. Halt writes on conflict. Limit numerical workers to two and keep evidence outside Git. Save `checkpoint --task ID --evidence TEXT` after each meaningful step, including the last tested revision, log reference and next action.
3. Run targeted validation and applicable regression suites. Commit a reviewable change, record the evidence path and `VERIFIED` in the queue, then check CI at the exact head. Update local receipts with the commit and CI outcome. A failed CI blocks downstream release until resolved. Push only the dedicated topic branch with a checked parent. Never auto-merge or force-push.
4. Continue directly to the next eligible item. Use `blocked` for an external dependency, `failed` for a transient error and `reopen` only with new evidence, using the same task and evidence arguments. The first failure defers work for 15 minutes. A repeated failure blocks that task until new evidence arrives. A prerequisite needs a committed verification record before its dependants can run. An expired lease permits a fresh claim and continuation from the journal.
5. Register newly demonstrated defects in dependency order with a falsifiable acceptance condition. Avoid idle loops and unchanged reruns. If no work is actionable, save the precise blocker and yield to recovery. Host availability, permissions, session duration and quota bound continuity.

Engineering states are `IMPLEMENTED`, `VERIFIED`, `BLOCKED` and `FAILED`. The queue also uses `READY` before work. Reserve `SCIENTIFICALLY_VALIDATED` for an independent, prospectively specified scientific evaluation. Claim comparisons and market data quality have their own vocabularies.

<details>
<summary>Superseded roadmap and historical research questions at cda18ec</summary>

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

</details>
