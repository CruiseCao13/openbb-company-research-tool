# Financial Return & Risk Verification

Contract `return-risk/1`, formula set `1.0.0`. Run `cresearch schema` for the transport schema and `cresearch capabilities` for method IDs, exact parameter names, units and per-metric tolerances. The [example](../../examples/verify-returns.json) is synthetic. Unknown top-level fields and duplicate JSON keys fail. Use finite JSON numbers in decimal units. An annual rate of 4% is `0.04`.

## Observations and data quality

Supply at least two strictly ordered, unique ISO dates. Each requires a positive close, nonnegative cash dividend per post-split share, and a positive new-shares/old-shares ratio. Declare no event as zero cash and ratio one. The initial close establishes ownership. Provide the prior close if the opening date has an event. No fees, tax, FX conversion, external flows or intraday ordering are modeled.

Use `raw` prices or `split_adjusted` prices with all cash expressed on that same basis and every ratio set to one. Exclude already dividend-adjusted prices. Reinvestment on the ex-date at the closing price is an explicit assumption. Each subsequent gross factor is `split_ratio × (close + dividend) / previous_close`. The Python ledger compounds shares, the [R reference](../../validation/return_risk.R) compounds adjacent gross factors. The engine cannot infer omitted dividends, undisclosed adjustments, identifier changes or delisting settlements.

For each declared action, `diagnostics.actions.events` decomposes that interval's return relative to the previous close. The split-adjusted price component is `split_ratio × close / previous_close − 1` and the cash component is `split_ratio × dividend / previous_close`. A simultaneous consolidation and distribution uses post-consolidation shares. Values are interval returns, so never sum contributions across dates to get a compounded return. A split-adjusted input only exposes the dividends passed in. Event coverage remains caller-declared.

Supply exactly one schedule. `expected_sessions` must list every observation date independently. `calendar: XNYS` uses the optional exchange-calendars package for daily sessions between supplied endpoints. Neither mode can see omissions outside the window. No filling, duplicate removal, silent sorting or crossing missing sessions. An optional `as_of` cannot precede the last observation. It does not establish historical public availability of revisions.

Specify frequency and annual periods P. Annual, quarterly and monthly require 1, 4 and 12. Daily, weekly and custom require an explicit caller convention. The caller is responsible for regular spacing on a supplied schedule. P is a positive integer up to 1,000,000. Effective annual `annual_rf` and `annual_target` must exceed −1. Convert both to constant period rates via `expm1(log1p(rate) / P)`. Confidence c lies strictly between zero and one. Very short histories, ill-conditioned ratios and serial dependence can make annualization and tail inference misleading.

## Definitions and comparison tolerances

Let W start at one and reflect reinvested wealth. For n successive returns r, use `r[t] = W[t]/W[t−1] − 1`, sample standard deviation s with divisor n−1, periodic risk-free f and target h. The comparison accepts an absolute difference at most `max(abs_tol, rel_tol × max(|submitted|, |computed|))`. These are regression budgets for unrounded binary64 inputs. They allow distinct operation orders, with more room for compounds and ratios. They do not quantify data uncertainty. A badly conditioned ratio can exceed its budget and requires inspection.

| Metric | Formula or convention | Unit | Abs | Rel |
| --- | --- | --- | --- | --- |
| total_return | W[n]/W[0] − 1 | fraction | 1e−13 | 2e−12 |
| annualized_return | expm1(P/n × log(W[n]/W[0])) | fraction per year | 2e−12 | 2e−10 |
| volatility | s(r) × √P | annual fraction | 1e−13 | 5e−12 |
| max_drawdown | minimum of W divided by running maximum, minus one | signed fraction ≤ 0 | 1e−13 | 2e−12 |
| sharpe | mean(r − f) × √P / s(r) | ratio | 2e−11 | 1e−9 |
| sortino | mean(r − h) × √P / √mean(min(r − h, 0)²), counting all n periods | ratio | 2e−11 | 2e−9 |
| var | ascending one-period losses −r at one-based rank ceil(nc) | decimal loss | 1e−13 | 2e−12 |
| expected_shortfall | mean of worst n(1−c) one-period losses, fractionally weighting the boundary | decimal loss | 2e−13 | 5e−12 |

See [Sharpe's differential-return definition](https://web.stanford.edu/~wfsharpe/art/sr/sr.htm), [PerformanceAnalytics on return and downside conventions](https://cran.r-project.org/web/packages/PerformanceAnalytics/PerformanceAnalytics.pdf), and [NumPy's inverted CDF convention](https://numpy.org/doc/stable/reference/generated/numpy.quantile.html). The table fixes the project's specific annualization and empirical tail choices. Losses can be negative. At c = 0.75 with four observed losses 0.4, 0.2, −0.1, −0.1 the VaR is 0.2 and ES is 0.4. For mass below one observation ES equals the worst loss. No parametric extrapolation.

A single interval cannot give sample volatility or Sharpe. Zero volatility or zero target downside leaves the associated ratio undefined. The containing result is `PARTIAL` and keeps the other values. No NaN or infinity is emitted. Historical panel defaults of 252 and zero rates remain isolated in the compatibility adapter. The old calendar CAGR spread appears as `sharpe_cagr_legacy_v1`.

## Claims and replay

`status` describes computation. `data_quality` describes the external inputs. `LIMITED` means date and type checks passed, with external source and action completeness still unverified. Missing observations give `MISSING`, invalid input gives `INVALID`. `source` is caller text. Preserve the original input privately. The SHA-256 digest covers sorted compact ASCII JSON excluding `claims` and `schema`. Numeric representation matters. A separate digest covers actual sessions. Record the environment and calendar version alongside the input.

Each claim supplies the value, unit, method, formula version, and exactly the listed parameters. Include `input_digest` from a prior computation to bind the input. Without it only the declared definition and number can be compared. A method, parameter, digest, version or unit difference yields `DEFINITION_MISMATCH` with differing fields. For comparable claims the signed difference is recomputation minus submission. Results are `MATCH` or `MISMATCH`. Malformed, incomplete, undefined and unknown claims are isolated. The CLI exits 2 on invalid or insufficient request data. A disagreement is a successful comparison and exits 0. Inspect each result before use.

## Valuation boundary

`dcf_path` accepts positive initial cash C, 1–1000 annual growth rates greater than −1, positive annual discount k and terminal growth g with −1 < g < k. Each end-of-year cash flow equals prior cash multiplied by one plus that year's growth. Add the discounted perpetuity `C[N] × (1 + g) / (k − g)` at the horizon. Keep all flows in a single currency and nominal or real basis. FCFF pairs with WACC for enterprise value, FCFE with cost of equity for equity value. `wacc` uses equity cost times equity weight plus debt cost times debt weight times one minus the tax rate. This implementation restricts costs, tax and debt weight to [0,1]. For scenario grids use paired, same-length numeric vectors with matching complete series labels, or broadcast a scalar. A matrix, a masked vector, a boolean or a nonfinite value is invalid. Pandas Series retain their index on WACC output. DCF values use input order. Unrepresentable discount calculations raise a floating point error. See [Damodaran's valuation materials](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/lectures/val.html). No forecast, capital structure or terminal growth is inferred. A small discount spread amplifies input error. [Hand and inverse checks](../../validation/test_metric_contracts.py) cover representative paths. Full valuation claim verification remains separate work.

## Independent historical replay

The optional [replay adapter](../../validation/replay_returns.py) checks the installed CLI against base R. It uses a local, split-adjusted Yahoo archive of prices, distributions and split events for AAPL and MSFT in 2020. No input is downloaded. The caller must have the corresponding capture and manifest. Keep both outside Git. With the installed CLI and Rscript on PATH, run from the checkout in the review environment.

```sh
python -m validation.replay_returns --archive "$RAW" --manifest "$MANIFEST"
```

The archive contains `yahoo-finance-data/stock_{prices,dividend_events,split_events}.parquet`. The manifest maps each relative path to an object with its expected `sha256`. The adapter checks hashes before using DuckDB. XNYS alignment is derived separately. It reverses the recorded split on earlier prices and cash for a second calculation on an equivalent share basis. It checks declared event dates, the price and cash decomposition, and the R reference using fixed 252-period annualization, 2% effective risk-free rate, zero target and 95% confidence. Those are test parameters.

The local capture produced 253 observations for each ticker, eight dividends and one split in total, with 16 comparable results within the published bounds. The largest absolute Python/R difference was 3.74e−14 or less. The source rounds distributions. A hash verifies the capture against its manifest and the two bases test arithmetic. Neither establishes market-data independence, historical availability, completeness beyond these dates or predictive performance. The CLI and public validation fixtures work without the archive.
