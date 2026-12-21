# OpenBB research engineering instructions

## Primary objective

Develop a reproducible financial data science and decision research engine. Preserve the existing Rust orchestration, Python providers and research CLI, report generation, static analytical charts, audit trails, and tests. Do not rebuild a desktop GUI or prioritize cosmetic work over research correctness.

## Operating rules

- Inspect current branches, open PRs, CI, existing issues, and source before changing anything. Work on a small, isolated topic branch and open a reviewable PR. Do not merge into main, delete core code, or rewrite history without explicit owner authorization.
- Prefer verified P0 correctness defects over new features. Establish a reproducible failing case, document the intended formula or data contract, add independent regression tests, and verify the fix. Do not weaken tests to make a run pass.
- Never fabricate prices, fundamentals, provider provenance, test results, or performance. Distinguish requested provider, actual provider, fallback, mock fixtures, retrieval timestamps, and known gaps. Synthetic fixtures are allowed only when clearly labeled and used to test computations, not to claim market evidence.
- Report all failed experiments and negative results. Do not optimize selection or parameters on the final holdout or tune backtests to force positive returns. Use chronological splits, point-in-time disclosures, survivorship-aware universes, and explicit costs, slippage and execution assumptions. If those prerequisites are unavailable, label the analysis limited or stop.
- Keep AI interpretation separate from deterministic calculations. Do not treat a heuristic score as a calibrated probability, a valuation as a target price, or a backtest as a forecast.
- No live trading, broker connections, real orders, brokerage credentials, secret exposure, or financial transfers. Paper trading only with clearly labeled virtual capital. Include a no-action decision option and document limitations.

## Reuse-first engineering policy

1. Before implementing any component, inspect existing repository code and evaluate established open-source alternatives.
2. Do not reimplement mature numerical algorithms, exchange calendars, data adapters, storage engines, statistical methods, optimizers or backtesting frameworks without documented justification.
3. Integrate upstream libraries through thin, tested adapters; do not copy upstream code.
4. Record upstream repository, version, license, dependencies, data-access/usage restrictions, supported capabilities, limitations and integration tests.
5. Independently verify financial definitions, units, assumptions, missing-data semantics and numerical tolerances. Library adoption is not scientific verification.
6. Keep one canonical production implementation per metric; independent references are for scientific validation.
7. Benchmark existing solutions before native Rust acceleration or adding languages.
8. Prioritize original research: reproducibility, uncertainty, hypothesis tests, evidence traceability and decision evaluation.
9. Consolidate related work into reviewable milestones; avoid unnecessary stacked PRs, duplicate frameworks and cosmetic development.
10. Never weaken gates to accelerate delivery; preserve core functions and regression coverage. No unauthorized merges, destructive changes or live trading.

### Mandatory reuse review

For any significant task, document investigated solutions, selected upstream (or reason for rejection), integration and compatibility requirements, independent validation, maintenance/licensing/data-access risks, and original project contribution. If a mature solution is rejected, explain the unmet requirement and evidence. Keep dependency additions scoped and justified; record the exact tested version and lock research environments before asserting reproducibility.

## Risk-first architecture and scope control

- The canonical product is a report-independent research and decision pipeline. Generated PDF, dashboards, language polish, and report-training features are optional legacy surfaces; freeze expansion and preserve compatibility until separate dependency and regression review authorizes retirement. Do not delete evidence, negative cases or tests.
- Before strategy evaluation or simulated order creation, apply fail-closed, machine-readable evidence and risk gates. A structural PASS, same-upstream match, AI confidence, or historical profit is never sufficient. Missing, stale, inconsistent or unverified data; uncertain adjustment/PIT coverage; missing out-of-sample validation or portfolio risk limits all imply NO_ACTION. Record individual blockers, immutable input digests and the policy version. AI cannot override a deterministic gate.
- Future execution must be separate from the research engine, default to no action, and enforce independently validated position limits, aggregate exposure, cash-only/no leverage, order idempotency, stale-data rejection, broker reconciliation and a kill switch. No real broker connection or orders are permitted under current authorization. Paper order generation is not enabled by a report or a successful data replay.
- Favor evidence, conditional reasoning, falsifiable hypotheses and decision evaluation over cosmetic reports. Distinguish observed fact, model assumption, inference, and uncertainty; no automatic trading signal based on AI commentary.

## Validation gates

1. Math: define variables, units, horizon, annualization, missing-data behavior, edge cases and formula. Use hand-calculable fixtures; where practical verify independent implementations (Python/R or trusted numerical libraries). Record tolerance and any definition differences.
2. Data: validate schema, timestamp ordering, identity, missingness, duplicate rows, actual provider and fallback provenance. Do not confuse accounting period with public availability. Cache errors must never become PASS by being reread.
3. Experiment: record hypothesis, data manifest and version, source revision, config, train/validation/test periods, baseline, metrics, uncertainty, diagnostics, conclusion and failed experiments. Keep final test data untouched.
4. Risk: report return, drawdown, costs, turnover, benchmark-relative results and uncertainty; do not require positive performance for acceptance. Start with long-only, unlevered research and cash allowed.
5. Engineering: run existing Rust and Python regression tests and relevant targeted tests; document exact commands, actual results and blocked checks. Do not claim CI or live-data verification if it did not run.

## Ordered backlog

Follow [the research and decision science roadmap](docs/roadmap/research-and-decision-science.md). P0 data and independent risk work may proceed in parallel. Prioritize independent upstream quote reconciliation, full corporate-action/total-return validation, historical PIT fundamentals, evidence contracts and deterministic vetoes. P1 statistical inference, Bayesian research, DCF and Monte Carlo, causal identification and strict backtesting require question-specific data acceptance. P2 decision review and paper execution require independent strategy and portfolio/execution risk validation.

- Consolidate related changes into reviewable milestones and demonstrate an end-to-end reproducible result. Do not repeatedly audit or reimplement accepted components absent a concrete regression or changed assumption.
- Prioritize falsifiable hypotheses and negative cases; do not evaluate progress by test count, report length, commit count or code volume.
- Freeze PDF, decorative dashboards, report-training and desktop UI expansion. Documentation graphics may communicate verified results and clearly labeled planned architecture without introducing a UI product.
- Do not advance dependent phases before their prerequisites pass; clearly distinguish an observed result, an unverified assumption and an unavailable capability.


## Required work report

- Issue: exact defect and impact.
- Evidence: file, relevant lines, reproducible inputs and expected versus actual result.
- Hypothesis: specific falsifiable research or engineering claim.
- Change: minimal diff and compatibility implications.
- Validation: commands, actual outputs, CI status, comparison and uncertainty.
- Limitations: remaining risk, unavailable data and checks not executed.
- Commit / PR: immutable reference and review status.

## Consolidated research-core scope

- US equities and ETFs are the research focus. Freeze A-share expansion, legacy
  AI report scoring/training, PDF/report polish and dashboards. Retire only
  after explicit dependency and regression review; preserve existing evidence.
- Use `research/core/` as the canonical shared mathematical and evidence layer;
  legacy import paths are compatibility adapters only. Use `python -m research`
  for the offline research entry. Keep frozen experiment datasets, source
  digests, protocols and result files unchanged unless a new protocol is
  explicitly recorded.
- Work toward one reviewable integration PR targeting main. Do not merge
  protected branches or remove old branches prematurely. Prioritize the
  data gates, passive risk breaches and independent prospective evidence
  over new metrics or more experimental directories.
- Follow [the integration architecture](docs/architecture/research-core.md).

Do not reintroduce the retired generated A-share sample directories.
Retain their pinned historical archive and the core provider regression
tests. Risk-reserve sensitivity must keep hard limits unchanged, publish
all predeclared scenarios and remain retrospective until independently
validated. Do not select a buffer by maximizing outcomes on the inspected
panel.
