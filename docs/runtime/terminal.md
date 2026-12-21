# Historical research from the terminal

Run `research-rs doctor` first. A LIMITED diagnostic means the installation needs attention. The research commands read local data only. The screen uses Chinese labels, USD and trading dates. Use `--json` for numerical values, sources, input digests, constraints, assumptions and machine status. The source archive ends in 2021. No live quote, account, report, remote model or order is involved. Keep JSON private.

[Captured terminal output](terminal-output.txt) includes stdout, stderr and exit codes from a clean checkout of 454e9c9. Company rows and input-level traces remain local. On that checkout all eight subcommands ran. The conflict example returned 3, the out-of-range date returned 3 and invalid arguments returned 2.

## One-time setup

Keep the source checkout in place. Use an existing frozen environment when present. On a new machine provision the reviewed sibling worktree and Python environment once. The repository contains the [source manifest](../../scripts/research_runtime/sources.json) and [runtime instructions](../../scripts/research_runtime/README.md). An authorized private data directory and its original receipts are required separately.

```sh
export RESEARCH_HOME="$(cd .. && pwd)"
git fetch origin integration/research-core
git worktree add --detach "$RESEARCH_HOME/integration" cda18ecf2f43465a3b11edfb2b8eeeb5cdcc285d
python3.13 -m venv "$RESEARCH_HOME/research-env"
"$RESEARCH_HOME/research-env/bin/python" -m pip install -r requirements-review.txt
cargo build --locked --manifest-path research-rs/Cargo.toml --bin research-rs
export PATH="$PWD/research-rs/target/debug:$PATH"
research-rs doctor
```

The defaults use the parent of this source checkout. Set `RESEARCH_HOME` once for another location with `integration`, `research-env`, `data/raw`, `data/derived` and `state/ledger.json`. Optional `RESEARCH_PYTHON` selects an interpreter. A command's `--data DIR` uses DIR and the adjacent state directory. Rscript is optional unless requesting independent verification. Use PATH or install it alongside the interpreter.

```sh
research-rs status
research-rs analyze NVDA
research-rs compare AAPL MSFT NVDA --verbose
research-rs valuation MSFT
research-rs decision MSFT --width 52 --no-color
research-rs replay STX --as-of 2017-09-29
research-rs backtest STX --as-of 2017-09-29
research-rs backtest --verify-r
research-rs events --verify-r --verbose
```

The separate [disclosure timing test](disclosure-clock.md) uses the saved matched controls and a prior-week placebo. It requires the local reviewed SEC records. Use `events --verify-r` to check session alignment and the matched bounds.

The exploratory default is the 2021-11-30 signal close. Override with `--as-of YYYY-MM-DD`. Use an XNYS session with 254 available closes and 22 subsequent calendar sessions. No future prices are needed for a judgment. Replay reconstructs the original six books and requires exact equality before computing a new conditional reading. Backtest opens later outcomes separately. Withheld cases retain their original reason. Missing fields display as a dash. Exit 0 indicates successful computation or diagnostic, 2 invalid usage, 3 incomplete inputs and 4 a failed engine contract. A partial comparison retains successful rows. Existing report workflows remain under `run` and `legacy-analyze`, older diagnostics under `provider-health`.

## Evidence and limits

The Python adapter checks the clean kernel revision, source and checkpoint hashes. Receipts detect drift relative to a trusted local ledger. They cannot certify an upstream. The exploratory join requires a visible original 10-K, cover share count within 5% after split conversion, and a single common issue reported by at least two recent 13F managers. The 185-day window, exact issuer-name match and 364-day fiscal age limit are conservative display filters. The mapping to a vendor ticker remains provisional. These examples are outside the frozen cohort.

The annual supplements are scoped to exact issuer, accession and fiscal end. They affect the current in-memory calculation only. See [statement arithmetic and four issuer releases](../../scripts/research_cli/supplements.py). [Apple](https://www.sec.gov/Archives/edgar/data/320193/000032019321000105/aapl-20210925.htm) includes commercial paper. [Microsoft](https://www.sec.gov/Archives/edgar/data/789019/000156459021039151/msft-10k_20210630.htm) excludes the separate cash exchange premium from principal repayments. [NVIDIA](https://www.sec.gov/Archives/edgar/data/1045810/000104581021000010/nvda-20210131.htm) includes intangible purchases in capital spending and excludes equipment financing from the net borrowing proxy. Prior-year comparatives enter only once the containing report is available. The later split multiplier reverses the archive's units for display. It never enters growth estimates. Distribution dates come from the archive. Four zero NVIDIA amounts use the issuer's declared cash converted to signal-date shares. Other unresolved zeros block the case. Precision, corporate actions and listing continuity remain unverified.

The kernel forecasts FY+2 operating cash less investment and separately prices current firm and equity claims using the modeled growth assumption. The cash forecast is a diagnostic. Reverse DCF solves the growth required to match the historical quote. The 4,096 common-shock draws (seed 7401) describe input sensitivity. The 126-day realized risk and daily excess-return HAC interval (five lags) use the French market plus RF as the benchmark. The six equal 21-day historical blocks are assumed scenarios, without calibrated probabilities. The starting book is 10% stock and 90% cash. Buy adds ten points, reduce halves the holding, sell exits, market adds ten points of benchmark exposure. Hold and wait have identical exposures. One-way costs are ten basis points on turnover.

## Conditional rule and validation

The new policy `paired-log-tv-v1` first respects the kernel's hard vetoes, funding and reserved risk limits. For the nominal leader versus each distinct feasible book, subtract one sixth of the range of paired log-wealth differences from their weighted mean. For six equal blocks this is the worst difference when up to one sixth of total probability mass moves. Require a lower bound above 1e-12 against every rival. A single feasible book is identified as such. Identical books share the result. Unstable rankings, incomplete evidence and universal vetoes are distinct states. Execution remains disabled on every path.

The new preference was designed after seeing the archive. This is a diagnostic replay. No frozen rule was edited. Recompute all sealed outcomes from the 21-session paths with the original capital drift and costs. Report date-equal returns and a descriptive HAC interval (one lag, ordered signal dates) on the preferred subset only. The incremental market book differs from a fully invested market index. Loss frequencies count individual cases. Vetoed books remain visible as counterfactuals. Independent R checks use anonymous values on stdin and enumerate all 36 transfers. That comparison accepts the original eligibility flags and checks arithmetic only.

No new package. Clap 4.6.1 and serde_json handle transport. DuckDB 1.4.3 and PyArrow 21.0.0 avoid duplicating storage. The pinned kernel uses pandas 2.2.3, NumPy 2.3.5, SciPy 1.17.0, statsmodels 0.14.6, exchange-calendars 4.11.1 and Pydantic 2.13.4. Base R 4.6.2 provides a separate numerical implementation. The existing dependency licenses and data access restrictions still apply. Reusing the reviewed valuation, risk, execution and replay functions avoids divergent Rust formulas or a second simulation framework. Private kernel helpers require coordinated upgrades and seal regression checks. No raw quotes, holdings, cases or credentials belong in Git.

Run the opt-in archive checks after building the binary.

```sh
RESEARCH_ACCEPTANCE_BIN=research-rs/target/debug/research-rs \
  PYTHONPATH=../integration:scripts/research_runtime \
  ../research-env/bin/python -P -m pytest -q validation/test_cli.py
```

## Acceptance record

VERIFIED for engineering on the Apple Silicon workspace. The clean checkout used RESEARCH_HOME pointing to the original authorized sibling directory. No source file changed during the run. At 454e9c9 the five PR workflows passed. Local commands included the following.

    cargo fmt --manifest-path research-rs/Cargo.toml --all -- --check
    cargo clippy --offline --locked -j2 --manifest-path research-rs/Cargo.toml --all-targets --all-features -- -D warnings
    cargo build --manifest-path research-rs/Cargo.toml --offline --locked -j2 --bin research-rs
    cargo test --offline --locked -j2 --manifest-path research-rs/Cargo.toml
    RESEARCH_ACCEPTANCE_BIN=research-rs/target/debug/research-rs env OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 VECLIB_MAXIMUM_THREADS=2 MKL_NUM_THREADS=2 PYTHONPATH=../integration:scripts/research_runtime ../research-env/bin/python -P -m pytest -q validation/test_{runtime,worker,expansion,followthrough,decision,risk,manager,archives,filing_clock,settlements,reconciliation}.py tests/test_finance.py ../integration/validation/test_review_risk.py validation/test_cli.py --tb=short
    ../research-env/bin/python -m pytest -q validation/test_rebuild_case.py --tb=short
    env OPENAI_API_KEY="" MPLBACKEND=Agg PYTHONPATH="$PWD/../research-env/lib/python3.13/site-packages:$PWD/../../openbb-company-research-tool/.venv/lib/python3.13/site-packages" ../research-env/bin/python -m pytest -q tests --tb=short

Rust passed 214 tests. The pinned Python run passed 109 including cross-language acceptance. Rebuild checks passed 3. The legacy suite passed 176 with 8 dependency warnings and 35 subtests. These suites overlap. The initial Python environment lacked the legacy plot dependencies. Putting the legacy path first then loaded an incompatible pandas and relative paths broke the chart subprocess. The final command keeps the pinned scientific environment first and supplies absolute legacy fallback paths only to tests.

The mobile-width and standard layouts, incomplete inputs and sealed output equality were checked locally. Of 186 origins, three stayed quarantined. Among the 183 scored, 31 preferred holding or waiting, 19 selling, 8 reducing and 125 had unstable rankings. The date-equal comparison in the preferred subset was −4.68 bp against waiting with a descriptive 95% interval of −21.06 to +11.70 bp. No demonstrated incremental value. The 23 budget misses among 136 budget-compliant holds remain unresolved.
