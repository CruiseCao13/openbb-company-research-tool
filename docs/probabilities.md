# Equity return probabilities

The [opt-in watchlist](../examples/probability-watchlist.json) contains nine named US equities and a separate SPY benchmark. The default monitor and the original AAPL/SPY study are unchanged. This is a convenience sample with technology, financial, industrial, healthcare, consumer and energy exposure. It does not represent the market. Selection and survival bias can affect every estimate.

This is an exploratory extension to the toolkit. It does not update historical protocols, private ledgers, trading decisions, databases, MCP tools or schedules. No broker, background process or paid provider is involved.

## Run the panel

Use the [monitor installation](../README.md#installation). Run the following in the repository root. Use an existing private parent directory outside the checkout. Set SIGNAL to the most recent completed XNYS session in YYYY-MM-DD format. Use a new directory for each signal.

```sh
export OPENBB_WATCHLIST="$PWD/examples/probability-watchlist.json"
umask 077
export SNAPSHOT="$HOME/equity-panel-$SIGNAL"
openbb-research probability-capture "$SNAPSHOT" --signal "$SIGNAL"
openbb-research probabilities "$SNAPSHOT"
openbb-research probabilities "$SNAPSHOT" --cost-bps 20 --json
```

Only the first command with the `probability-capture` verb contacts the network. It uses the existing bounded Yahoo chart transport for one 2-year daily chart per configured symbol, with dividend and split events. Run only with authorized data access. The command requires a new directory, starts at least 30 minutes after the close and must finish before the next XNYS open. It preserves failures and stops the remaining requests after HTTP 401, 402, 403 or 429. A captured response still needs validation. A partial capture exits 2. Inspect available results even after an incomplete batch.

The two analysis commands read local files only, without consulting older database observations. Use the same watchlist throughout. A complete primary panel returns SUCCESS. Missing estimates yield PARTIAL when some results exist, including sensitivity-only results. No usable equity windows gives INSUFFICIENT_DATA and exit 2. Consult each row and the primary window before interpreting the overall status. A complete calculation still carries LIMITED data quality.

### Snapshot contract

- `universe.panel.json` records the signal, benchmark and complete companies object. Every symbol must have a distinct ten-digit CIK. CIKs in the [SEC ticker directory](https://www.sec.gov/files/company_tickers_exchange.json) help identify issuers. A chart alone does not independently verify a security class.
- Each `TICKER.chart.json` holds one unmodified chart response. Each `TICKER.receipt.json` stores the request URL, UTC started and finished times, byte size and SHA-256. Existing one-year captures with the same evidence are also accepted. Keep every response separate. Never splice, extend or repair price series across captures. A failed request has an error in its receipt.
- Verify the symbol, USD currency, instrument type, US venue, New York timezone, session timestamps, latest market clock, capture window and digest. The current metadata price cannot replace a missing daily close. An invalid issuer remains visible. Missing benchmark data removes relative measures only. Missing equity data prevents a full-universe joint result for that window.
- The [adapter](../openbb_company_research_tool/monitor/panel.py) uses split-adjusted daily chart closes excluding distributions. The [wealth ledger](../research/core/finance.py) reinvests cash dividends at each ex-date close. Split factors remain one because the chart already includes splits. Do not supply dividend-adjusted closes. Unknown events, duplicate dividend dates and gaps in the required schedule are rejected. An omitted provider event can still go undetected. Delisting settlements, identification changes and revisions require separate evidence.
- Keep captures, receipts, output JSON and hashes private. The input fingerprint binds source evidence, the pinned universe, parameters, calendar version and method version. A local receipt cannot prove vendor authenticity.

## Read the estimates

The target starts at the first session close after the signal and ends 21 trading intervals later. One block has 22 closes. The main six non-overlapping blocks share endpoints and require 127 complete scheduled closes. Additional 12- and 18-block windows require 253 and 379 closes. Calendar conventions use exchange-calendars 4.11.1 with XNYS as the shared US schedule. The optional monitor already pins SciPy 1.17.0 (BSD-3-Clause), used for beta quantiles.

The primary window ends on the signal. Separate sensitivity panels end one and two sessions earlier with the same target. Their inputs were collected at signal time. They are neither predictions made on earlier dates nor replacements for a missing primary result. The latest common six-block lag is a coverage indicator. The windows and shifts overlap. Never concatenate them as additional independent evidence.

The [calculation](../research/core/probabilities.py) rounds returns and drawdowns to 12 decimal places before comparison. Four mutually exclusive bands use cutoffs −10%, 0% and +10%. The exact lower edge belongs to the higher band. A flat return is nonnegative. Given an unknown common distribution, the model treats historical and future blocks as conditionally independent draws.

| Output | Definition |
| --- | --- |
| Historical frequency | Count divided by the number of blocks n |
| Four predictive probabilities | Symmetric Dirichlet prior with 0.5 per band. Each estimate is (count + 0.5) / (n + 2). An unobserved band has positive prior mass. |
| Loss estimate | The two negative bands combine to (losses + 1) / (n + 2). The 95% equal-tailed interval describes the assumed loss-rate parameter under Beta(1,1), not a range of returns. |
| Prior sensitivity | Compare symmetric beta priors with shape 0.5, 1 and 3. The spread is a sensitivity measure. |
| Trail benchmark | Count strict underperformance within exactly paired blocks. Ties are separate. Joint downside counts blocks in which both returns are negative. |
| Path risk | Count blocks where peak-to-trough drawdown reaches 10% within the block, including blocks that recover. Historical worst and median returns describe endpoints. |
| Cost sensitivity | Subtract a fixed round-trip cost as a fraction of initial capital. Default 20 basis points is illustrative. Main results remain gross USD. |
| Joint risk | Count contemporaneous negative equity returns across the whole list. SPY is excluded from breadth. The threshold is at least half, rounded up. Each aligned block contributes a single event. |

Each additional binary event uses its own Beta(1,1) prior. These marginal estimates are separate diagnostics and must not be multiplied to infer joint risk. With two losses in six blocks the sample frequency is 2/6 and the predictive loss estimate is 3/8. This small sample cannot resolve fine differences between issuers.

A changing business, an earnings surprise or a new volatility regime can invalidate the common-distribution assumption. This model does not condition on company fundamentals or future events and does not infer fair value. It omits taxes, FX, security lending and personal trading costs. No estimate is calibrated or a trading instruction.

## Score a mature origin

Use the [registration ledger](evaluation.md) for new research. The following single-report workflow remains available for original version 1 forecasts.

Save the JSON once before the next open and retain its SHA-256 outside the snapshot at that time. Keep the original directory immutable. The example uses shell noclobber to avoid overwriting an existing report.

```sh
(set -C; openbb-research probabilities "$SNAPSHOT" --json > "$SNAPSHOT/forecast.panel.json")
python -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$SNAPSHOT/forecast.panel.json"
```

After maturity, supply a separately captured directory at or after the target close and the original digest. Preserve the same environment and watchlist. Set OUTCOME and PIN to those values.

```sh
openbb-research probability-score "$SNAPSHOT" "$OUTCOME" --sha256 "$PIN"
```

Only unshifted six-block equity forecasts enter the primary score. Legacy comparisons derived from archived windows are retrospective and are kept outside the registration ledger. The reader checks the saved digest, rebuilds the original report, checks the declared timing, and requires all 22 outcome closes. The realized label is one for a negative total return. Brier error is (forecast − label)². Improvement is 0.25 minus that error, relative to a constant 50% forecast. Missing forecasts and outcomes remain visible. The benchmark is separately labeled in the configured universe. Zero scored equities gives INSUFFICIENT_DATA even when the benchmark can be scored.

A local digest cannot prove when it was recorded. Keep independent evidence of registration. Later captures may reflect revisions. Scoring is read-only, so deduplicate by origin, ticker and method before any aggregation. Overlapping outcomes and market-wide shocks make naive sample sizes misleading. Individual scores do not establish calibration.
