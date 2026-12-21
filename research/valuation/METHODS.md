# Annual valuation v1

All amounts are nominal USD and all rates are fractions. The public entry
`research.valuation.evaluate(snapshot, drivers, out)` reads the pinned panel
and a private `drivers.parquet` built by `research.data.drivers`. It writes
separate private tables and returns aggregate diagnostics. Join estimates
by security ID, day, CIK and accession. Only `errors.parquet` contains outcomes.
The SHA-256 of the supplied driver file identifies the input. It does not
independently authenticate that file.

## What can be falsified

The operating model should have a lower mean absolute error than carrying
forward annual CFO less capital spending. Divide each absolute error by its
own positive starting cash proxy and compare on identical pairs. An equal
or higher error fails this descriptive hurdle. Zero pairs leave it unresolved.
The rows overlap within issuers and years. No significance claim is implied.

Use the existing integrity quote and filing screens, including a retrospective
split-scale filter, positive cash proxy and nonfinancial screen. Match the
latest available original 10-K, excluding it at the first amendment cutoff.
The latest three consecutive fiscal reports, at least two, supply the model.
There is no interpolation across gaps. The latest filing already falls in
FY+1. Forecast FY+2 by compounding revenue twice at median historical growth,
bounded at −10% and +15%. Multiply by median operating margin, add the median
CFO minus operating income ratio to sales times projected sales, then deduct
sales times median capital spending intensity. This cash bridge includes
interest, tax, accruals and working capital effects without identifying their
separate causes. The benchmark is flat CFO less capital spending.

Score only a complete FY+2 whose first day follows the quote date and lies
365–372 days after the origin fiscal end. Take the initial reported outcome,
including negative cash, available before 2022. Do not roll to a later year.
Also report paired mean absolute errors for revenue, operating earnings,
CFO and capital spending in USD and operating margin in fractional units.
Each benchmark carries forward its own last observation. A missing target
removes that component only. These secondary diagnostics are descriptive.
Missing targets can bias the paired sample. No FY+1 partial-year outcome,
DCF price or subsequent investment performance enters this score.

## Valuation assumptions

* The closing price times fiscal-end common shares approximates market equity.
  Dilution and share changes after that date are unresolved. The historical
  adjusted close series supplies 252 daily returns ending before the quote.
  Regress stock excess returns on French daily market excess returns with
  intercept. Compound the last 63 daily French RF values and annualize by
  four. This short-rate proxy plus beta times an assumed 5% premium is the
  annual equity hurdle. Factor vintages and adjusted prices are retrospective.
* FCFF adds interest times one minus effective tax to CFO less capital spending.
  Tax requires positive pretax profit and an observed ratio in [0, 1]. Debt cost
  uses reported interest divided by average opening and closing gross book debt.
  Two explicit zero debts and zero interest remove the debt contribution.
  WACC weights closing gross book debt against market equity. Add all cash
  as if excess and deduct gross debt to bridge firm value to common equity.
  The corresponding reverse target is market equity plus gross debt less cash.
* FCFE adds signed net borrowing to CFO less capital spending. It is discounted
  at the equity hurdle and inverted against market equity directly. Missing
  borrowing blocks this path. No assumption substitutes zero for missing data.
* The five-year constant growth DCF uses the most recent annual flow as a
  run-rate at the quote date. Projected sales growth proxies cash growth.
  This assumes stable margins and financing ratios. The operating forecast
  above is scored separately. Discounts must exceed terminal growth. An
  out-of-range reverse solution stays null. Negative residual equity under
  the simplified bridge is a diagnostic, never a tradable price.
* Bear, base and bull set a common shock to −1, 0 and 1. Each unit raises
  growth by three percentage points and terminal growth by half a point
  from 2%, while lowering the equity hurdle by one point. WACC is recomputed.
  Seed 7401 produces 4,096 common symmetric triangular shocks over that
  range. The 5th, 50th and 95th percentiles are conditional scenario values.
  Neither the dependence nor the shock law has been calibrated. Invalid
  endpoint or draw domains suppress the entire interval.

Selection, document coverage, price lineage, financing assumptions and the
absence of independent forward evidence keep every action at `NO_ACTION`.

## Post-run diagnostics

`research.valuation.diagnostics.summarize(folder)` reads the four private
output tables after the first historical run. These additional descriptions
were selected after observing outcomes. They do not change the forecast,
eligibility or primary measure. Positive gain means lower scaled errors
than flat. Along with the original mean, inspect median errors, dollar MAE,
the mean after removing the largest two improvements, equal-issuer weights
and the range of means when omitting each issuer in turn. Resample whole
issuers with replacement 10,000 times using seed 7402 and retain row weights
within each draw. The 2.5th and 97.5th percentiles omit common macro and
industry shocks. They do not establish independent evidence.

For a separate sensitivity, shift only the firm or equity discount rate by
±100 basis points, holding both growth rates fixed. Compare per-share moves
against each positive base and count out-of-domain rows separately. Coupled
bear and bull medians use identical rows valid at both endpoints.
