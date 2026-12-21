# Auxiliary H5 execution evidence

This post-hoc check joins actual reported execution-price statistics to the
panel. The original H5 loss analysis stays unchanged. No order-level fills,
broker accounts, routing instructions or commissions are available.

    python -m research.panel.executions "$EDGA_RAW" "$REPORT" "$OUT"
    python -m pytest -q validation/test_executions.py

Add --capture for a new private raw directory. REPORT contains
issuer_months.parquet and H5_forecasts.parquet from the previous run.
Both file digests are included in summary.json. Keep archives, logs and
the two Parquet tables private. The aggregate summary and sources manifest
contain no symbol rows.

## Definitions and data scope

- [EDGA legacy 605 reports](https://www.cboe.com/markets/us/equities/regulation/605/edga)
  July 2018 through June 2021. Each public archive is captured with
  UTC request and completion times, size, URL and archive and member digests.
- [Rule 605 plan, section VI](https://cdn.cboe.com/resources/regulation/Rule605Plan.pdf)
  legacy 26-field records. Size code 21 denotes orders for 100–499 shares.
  Marketable limits (12) and market orders (11) are kept separate.
  Shares executed by the receiving venue plus routed fills must equal
  price-quality totals and latency totals. Missing spreads and invalid
  counts are excluded. Timing buckets stop at 30 minutes, so a failure
  to reconcile does not necessarily mean erroneous reporting.
- [SEC effective spread definition before amendment](https://www.sec.gov/files/rules/final/2024/34-99679.pdf)
  Field 18 times 50 is one-way midpoint cost in cents per share. We use
  exact executed-share weights for pooled costs. Do not translate with
  split-adjusted prior closes into purported execution-time basis points.
  Data omit commissions, venue fees, taxes, delay and missed-order costs.
- Match the previous calendar month's issuer observation to the next
  month of EDGA outcomes by exact symbol, requiring a continuous active
  spell over the outcome month and no unresolved collision. This ex post
  survival filter can bias results. The link is provisional. A symbol is
  not a permanent ID. Missing months and nonfills are never zero cost.

## Interpretation

Use prior price-impact percentile rank, lagged log close, volatility, size,
report-month and two-digit industry fixed effects. Months need at least
30 complete unflagged observations. The displayed change spans the 25th to
75th impact percentile. Month and industry two-way clustered uncertainty
is fragile. The fitted contrast variance is positive but the full estimated
covariance has nonpositive nuisance diagonals. Treat the confidence interval
as nominal and do not use the unadjusted test for any acceptance decision.

The plain cell regression is very sensitive to sparse, high-price cells.
The most extreme marketable-limit cell had only ten executed shares.
A separately labelled post-hoc sensitivity uses executed-share weights.
Both nominal intervals include zero. The sign does not establish a causal
liquidity penalty. The single-venue, single-size-bucket panel covers a
subset of US order flow. Keep NO_ACTION and retain the broad execution-cost
verification blocker.
