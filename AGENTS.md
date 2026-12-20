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

## Validation gates

1. Math: define variables, units, horizon, annualization, missing-data behavior, edge cases and formula. Use hand-calculable fixtures; where practical verify independent implementations (Python/R or trusted numerical libraries). Record tolerance and any definition differences.
2. Data: validate schema, timestamp ordering, identity, missingness, duplicate rows, actual provider and fallback provenance. Do not confuse accounting period with public availability. Cache errors must never become PASS by being reread.
3. Experiment: record hypothesis, data manifest and version, source revision, config, train/validation/test periods, baseline, metrics, uncertainty, diagnostics, conclusion and failed experiments. Keep final test data untouched.
4. Risk: report return, drawdown, costs, turnover, benchmark-relative results and uncertainty; do not require positive performance for acceptance. Start with long-only, unlevered research and cash allowed.
5. Engineering: run existing Rust and Python regression tests and relevant targeted tests; document exact commands, actual results and blocked checks. Do not claim CI or live-data verification if it did not run.

## Ordered backlog

- P0: math correctness (rolling return, Sortino, Sharpe and Information Ratio definitions); Python regression CI; actual-provider provenance and truthful fallback; remove fixed history truncation without breaking the report contract; point-in-time financial statements; cache/validation checks.
- P1: versioned Parquet/DuckDB research datasets; DCF/reverse DCF, sensitivity and Monte Carlo valuation; Value, Quality, Momentum research; time-series baselines and walk-forward backtesting.
- P2: constrained portfolio risk and stress scenarios; probability calibration and decision journals; performance attribution; paper-trading ledger and reconciliation.
- Implement one narrow change per round. Do not advance a dependent phase before prerequisite evidence and tests pass. Avoid claiming milestones deliver predictive performance.

## Required work report

- Issue: exact defect and impact.
- Evidence: file, relevant lines, reproducible inputs and expected versus actual result.
- Hypothesis: specific falsifiable research or engineering claim.
- Change: minimal diff and compatibility implications.
- Validation: commands, actual outputs, CI status, comparison and uncertainty.
- Limitations: remaining risk, unavailable data and checks not executed.
- Commit / PR: immutable reference and review status.
