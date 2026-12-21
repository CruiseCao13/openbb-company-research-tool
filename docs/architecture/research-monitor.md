# Local research monitor

Use a separate private directory. The example assumes Python 3.13 and a checked-out copy of this revision. No paid credentials, brokerage connection or model client are required.

```sh
python -m pip install ".[monitor]"
export OPENBB_MONITOR_HOME="/path/to/private/monitor"
export OPENBB_WATCHLIST="$PWD/openbb_company_research_tool/monitor/watchlist.json"
openbb-research doctor --json
openbb-research monitor once --rounds 2
openbb-research monitor start
openbb-research monitor status --json
openbb-research analyze RKLB
openbb-research compare RKLB SPY --json
openbb-research valuation MSFT --json
openbb-research risk RKLB --json
openbb-research verify RKLB --json
openbb-research events RKLB --json
openbb-research snapshot RKLB --json
openbb-research mcp serve
```

`cresearch` is a compatibility alias. `verify` with no ticker keeps the offline stdin protocol. Use `monitor stop` for a cooperative stop after outstanding network work. `monitor once --offline` reads cached sources only. Two finite rounds separate market and disclosure work from publication feeds, respect due times and report inserted rows. The background process uses a per-database file lock, committed SQLite cursors, bounded response sizes, per-feed delays, shared denial cooldowns and an 8 GiB disk floor. The runtime is local POSIX. On a new login restart with the same database and configuration, or use the existing local recovery automation.

### Data contract

- Copy the packaged watchlist to a private location to change tickers or cadence. Give each security an explicit CIK. The current adapter handles one security per issuer and protects against reassigning a configured ticker. Changes to corporate identity or ADR ratios require manual evidence. XNYS serves as a US session proxy, including for OTC observations.
- Live adapters request delayed Yahoo chart data, [SEC submissions and XBRL](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), Google News RSS, [Treasury yields](https://home.treasury.gov/resource-center/data-chart-center/interest-rates), [Federal Reserve releases](https://www.federalreserve.gov/feeds/press_all.xml) and [FRED DGS10](https://fred.stlouisfed.org/series/DGS10). Set `SEC_USER_AGENT` locally with genuine contact information for EDGAR requests. Respect [SEC access policy](https://www.sec.gov/about/developer-resources). A missing contact disables that adapter. Project data should stay private subject to the applicable source terms.
- The chart call polls daily bars on a 30-minute schedule in session. The current bar is provisional until the scheduled close plus 30 minutes. No tick feed or exchange real-time entitlement. Filing checks, policy feeds and headline searches target hourly intervals, macro data four hours, US-GAAP facts six hours. These are polling targets, subject to source access, quotas and machine availability. A new input refreshes calculations on that pass. Captured prices exclude dividend reinvestment and already reflect splits. Reported cash distributions enter the return calculation once.
- Optionally set `OPENBB_ARCHIVE` to a private root containing the [reviewed Parquet layout](../../openbb_company_research_tool/monitor/capture.py). Adjacent `.parquet.json` receipts include sha256, url and acquisition start. Files are verified before import, then unchanged captures are skipped. The initial 20-company case used Yahoo and US-GAAP captures with historical accessions. A new installation without those inputs may have narrower coverage. A digest proves local file consistency only. Two representations of the same Yahoo close are compared at the four-decimal rounding boundary, never counted as independent quotes.
- Every observation stores its entity key, event and disclosure dates when known, collection time, source, quality, digest and an immutable JSON payload. Computations add a calculation time. Unknown dates remain null. Filed-day proxies are delayed to the next UTC date. Later annual comparative rows cannot silently replace an original annual period in the monitor. This is a current research snapshot, not a complete vintage or historical security master. Treat all headlines as unverified. Link filings by accession and retain policy publications in US_POLICY without assuming a company impact.

### Comparisons and limitations

The [adapter](../../openbb_company_research_tool/monitor/dual.py) calls FinanceToolkit 2.1.4 on the same normalized observations as the [kernel](return-risk.md). Volatility uses the diagonal of the toolkit covariance matrix. A zero opening return supplies the initial peak. Annualized arithmetic Sharpe averages the toolkit standardized returns. Sortino, interpolated VaR and threshold-based CVaR differ from the kernel conventions. A raw gap in these comparisons is diagnostic only. Jensen alpha uses arithmetic annualization. The two-asset 50/50 risk contribution is a diagnostic allocation. Binary Kelly requires an externally labeled probability and distribution, with the retained experiment's limits. It never uses observed success rates as a forecast.

Ratios use the latest eligible annual USD filing and report the fields they require. Toolkit ROIC uses earnings less dividends divided by average debt plus equity. The P/S multiple uses market capitalization over annual revenue. Market capitalization uses the latest unambiguous disclosed share count and a later close, so it is a proxy. Debt includes reported long-term debt and identified short borrowing. Missing components, foreign share classes, banks and negative cash flow limit applicability. FCFF adds after-tax interest to operating cash less capital spending. FCFE adds reported long-term net borrowing when available. These are proxies.

For eligible cash flows use the 3-month yield as a constant rate proxy and historical benchmark growth as a conditional CAPM input. Use no nominal terminal growth. Stress five years of growth above and below flat cash by the median absolute historical change when admissible. The reverse case solves for growth in [−0.99, 3]. The pinned Toolkit DCF discounts the starting flow as a future period. Preserve the definition difference even at coincident values. A peer multiple applied to a loss-making business is a scale comparison. It does not establish fair value, positive future cash flows or a price target.

### MCP, recovery and independent checks

Start `openbb-research mcp serve` as a child process of the client with the same private monitor directory. Tools read existing SQLite data or compute on bounded input. No model-supplied SQL, paths or network endpoints. No HTTP listener. Only a local operator can opt into a separate `--allow-record` process. Keep this flag out of default clients. Decision IDs, original model, rationale, assumptions, evidence, frozen snapshots and random comparison seed are append-only. Local database administrators still control the files. No tamper-proof storage claim.

Forward evaluation starts at the next full session close and waits for the complete window and paired actions. It uses the declared exposure, common costs, a seeded random security from the frozen list, SPY and same-weight buy-and-hold. A static funded long has identical returns to its matched buy-and-hold control. This protocol cannot establish active timing skill. Missing data defers settlement. No production judgments are seeded.

```sh
openbb-research monitor backup --file /private/path/study-backup.db
OPENBB_MONITOR_HOME=/private/path/new-root openbb-research monitor restore --file /private/path/study-backup.db
python -m pytest -q validation/monitor
python -m validation.monitor.reference
python validation/monitor/client.py
```

Restore targets must be fresh. The last two checks use the private case, base R and an installed environment. The public tests instead create disposable stores for permissions, recovery, time boundaries and provider errors. Missing data and unverified real-world assumptions remain visible even after an engineering pass.
