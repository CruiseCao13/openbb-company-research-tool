# v5 Roadmap

## P0 Completed / In Scope

- Rust control plane for CLI, run folders, provider orchestration, validation, rendering, pack, batch, and quality evaluation.
- Python provider adapters for OpenBB-style US data and China A-share fallback paths.
- Typed provider, AI, status, validation, training-case, and batch contracts.
- Parser / normalizer layer before AI, chart, table, and report rendering.
- Markdown report, static HTML dashboard, core chart/table surfaces, PDF-or-unavailable audit.
- Batch evaluation, quality scoring, training-case generation, and reproducibility manifests.

## P1 Next

- Reproducible research datasets, point-in-time inputs, and data-quality tests.
- Statistical baselines and time-series experiments with documented hypotheses and metrics.
- Research portfolio view without trading.
- More chart types: margin bridge, debt maturity, peer comparison, valuation bands.
- Bilingual executive summary.
- Parquet/Arrow batch matrix export with Polars aggregation.

## P2 Later

- Walk-forward validation, leakage checks, and out-of-sample comparison against baselines.
- Research backtests with transaction costs, robustness checks, and reproducible experiment artifacts.
- Real-time quote context with stale-data warnings.
- HK / ETF / additional market providers.
- Local quality classifier or embeddings.

## P3 Deferred

- Desktop GUI / Tauri / React Studio and interface-only work.

- Real trading.
- Broker execution.
- AI-directed order placement.
- Target prices and short-term price forecasts.
