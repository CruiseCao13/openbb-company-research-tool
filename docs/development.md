# Developer guide

## Trace a calculation

Start with the [small fixture](../examples/verify-returns.json). It includes a split, distributions and deliberately incorrect claims. Compute each interval by hand and compare it with `diagnostics.actions`.

1. [The entry point](../openbb_company_research_tool/__main__.py) parses `openbb-research verify` from stdin. It rejects duplicate keys and non-finite JSON. The [public package](../openbb_company_research_tool/__init__.py) exports the same functions for direct imports.
2. [Verification](../research/verification.py) checks dates, units, actions and the supplied schedule or XNYS calendar. It compares method and parameters before testing numeric differences. Read [the metric contract](architecture/return-risk.md) alongside it.
3. [Finance](../research/core/finance.py) compounds the share ledger and calculates path metrics. [Math](../research/core/math.py) handles period returns, volatility, drawdown and ratios. [Business](../research/core/business.py) inverts DCF with SciPy. [Activity](../research/core/activity.py) summarizes turnover and [binary](../research/risk/binary.py) checks a constrained hypothetical distribution.
4. For the study, [capture](../openbb_company_research_tool/monitor/capture.py) validates hashes and extracts rows with DuckDB. [Store](../openbb_company_research_tool/monitor/store.py) versions normalized records in SQLite. [Analytics](../openbb_company_research_tool/monitor/analytics.py) constructs requests, matches the benchmark and stores snapshots. [Dual](../openbb_company_research_tool/monitor/dual.py) calls FinanceToolkit model functions directly.
5. [Study](../examples/study.py) runs [R](../validation/return_risk.R), paired inference and rolling statistics. [Presentation](../openbb_company_research_tool/presentation.py) and [figures](../openbb_company_research_tool/figures.py) read only its published aggregates. A stored query follows [CLI](../openbb_company_research_tool/monitor/cli.py) → [Research](../openbb_company_research_tool/monitor/service.py) → SQLite. It does not fetch prices on demand.

The [Rust library](../research-rs/crates/research-core/src/normalizer.rs) normalizes archived provider payloads in memory. It keeps missing prices and signed statement rows. The [provider fixtures](../validation/provider_compat) retain historical field names for offline regression tests only. Neither is imported by the Python kernel. The [archive](archive.md) also covers pre-5.0 commands and frozen studies.

## Replay the historical study

Use the [full installation](../README.md#installation) on macOS or Linux. The reference run used Python 3.13.2, NumPy 2.3.5, pandas 2.2.3, SciPy 1.17.0 and base R 4.6.2. See [the optional dependency review](architecture/monitor-reuse.md) and [package pins](../pyproject.toml).

The [manifest](../examples/sources.json) lists eight revision-specific Parquet URLs, relative paths, sizes, retrieval times and SHA-256 hashes. Obtain authorized copies under a directory of your choice, preserving each `path`. The files total about 2.16 GB. Avoid duplicate downloads if the hashes match. The repository contains no raw market history.

- The [market archive](https://huggingface.co/datasets/bwzheng2010/yahoo-finance-data) supplies split-adjusted closes excluding dividends, ex-date amounts, split records, Treasury rates, profiles and filing metadata.
- The [Companyfacts archive](https://huggingface.co/datasets/DenyTranDFW/edgar_xbrl_companyfacts) supplies US GAAP facts and shares outstanding. [Apple’s filing](https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm) is the primary reference for FY2025.

Set `OPENBB_ARCHIVE` to the directory containing `yahoo-finance-data` and `edgar_xbrl_companyfacts`. Use a separate writable study directory. Run in the checkout.

```sh
export OPENBB_ARCHIVE="/absolute/path/to/captures"
export OPENBB_MONITOR_HOME="$PWD/.local/study-2025"
export OPENBB_WATCHLIST="$PWD/examples/window.json"
python -m examples.replay
python -m examples.study
openbb-research charts examples/study.json --out docs/figures
openbb-research report examples/study.json --out docs
```

The replay rejects a populated unrelated database. Repeating it reuses matching captures. The study step overwrites the local aggregate JSON after a successful calculation. Rounding differences between environments can change tiny residuals. Inspect the per-method tolerances before interpreting a diff. To rebuild from scratch, choose a new empty directory.

The cutoff is December 31, 2025. A filed date without a time becomes eligible the following UTC day. Original annual statements use 330–380 day flow periods and filings within 150 days of fiscal year-end. A later historical capture cannot establish what an investor saw at the time. Both series use 251 closes on the XNYS schedule as a common US trading calendar. The 250 returns and annualization factor of 252 have distinct roles.

The optional [worker](../openbb_company_research_tool/monitor/worker.py) and [feeds](../openbb_company_research_tool/monitor/feeds.py) support an explicitly requested single refresh. Use another database and unset the study variables first. SEC requests require an operator-supplied contact in `SEC_USER_AGENT`. The [outcome evaluator](../openbb_company_research_tool/monitor/forward.py) only evaluates previously recorded decisions. No daemon is installed.

## Reproduce the mathematics

- **Fixed-income proxy.** The terminal three-month Treasury observation is treated as an effective annual rate throughout the sample. This is an ex-post convention. It cannot represent a real-time cash strategy.
- **Paired risk.** Let Σ be daily sample covariance and w daily target weights. Correlation divides covariance by both sample deviations. Beta is asset–benchmark covariance divided by benchmark variance. Jensen’s alpha is `P × mean(r − f − beta × (b − f))` for period returns and risk-free rate f. Annual component volatility is `sqrt(P) × w[i] × (Σw)[i] / sqrt(w'Σw)`. The example assumes daily rebalancing without costs. SPY against itself is a control.
- **Rolling windows and inference.** The last 21 daily returns give a compounded return and annualized sample deviation. The paired two-sided t-test uses daily AAPL minus SPY returns, treating days as independent. Its confidence interval is descriptive under that assumption.
- **Multiples.** P/E uses diluted EPS. P/B and P/S use equity capitalization over book equity and sales. EV adds identified debt and subtracts cash. EBITDA here is operating income plus depreciation and amortization. Fiscal data, shares and market values have distinct dates. Net borrowing in the equity proxy excludes commercial paper changes.
- **Sensitivity.** The 25 scenarios are explicit assumptions. Solve for constant annual growth on [−99%, 300%] with the same five-year horizon and terminal growth. An unbracketed solution is unavailable. The [grid test](../validation/test_study.py) discounts every path independently and checks the inverse roots. [Reference cases](../validation/monitor/test_dual.py) also cover WACC and the different initial-flow timing in Toolkit DCF.

## Local MCP

A client starts the installed executable as a child process. Pass absolute paths, with no shell expansion inside the JSON. A client supporting a `mcpServers` map can use the following entry.

```json
{
  "mcpServers": {
    "research": {
      "command": "/absolute/path/to/.venv/bin/openbb-research",
      "args": ["mcp", "serve"],
      "env": {
        "OPENBB_MONITOR_HOME": "/absolute/path/to/.local/study-2025",
        "OPENBB_WATCHLIST": "/absolute/path/to/examples/window.json"
      }
    }
  }
}
```

With the study environment exported, run `python -I validation/monitor/client.py`. It starts the server, checks read-only annotations and calls all tools including `get_company_snapshot`, `compare_companies` and `verify_calculation`. No hosted client or remote connection is required. The explicit recording flag is excluded from this configuration. Permission tests use a disposable database.

## Check a change

```sh
python -m pip check
python -m pytest -q tests validation
cargo fmt --manifest-path research-rs/Cargo.toml --all -- --check
cargo clippy --locked --manifest-path research-rs/Cargo.toml --all-targets -- -D warnings
cargo test --locked --manifest-path research-rs/Cargo.toml
```

[CI](../.github/workflows/kernel.yml) installs a minimal wheel outside the source tree, checks the API and CLI, and tests optional features separately. The published exhibits are regenerated from aggregates and checked byte for byte. The public test jobs do not retrieve the market capture.
