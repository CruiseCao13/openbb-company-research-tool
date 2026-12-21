# Data integrity follow-up to the US historical panel

This is a retrospective follow-up. The original results, company-month
selection and 2022–24 exclusion remain unchanged. No data from the new
issuer screen enter the original model. Never replace an unknown recovery
by zero, a last price, a bankruptcy indicator or a disappearance.

## Cash-flow scenarios

First eligible observation per original annual report of a nonfinancial
issuer. Require a positive filing cash proxy, quarter mark age at most
180 days, financial period age at most 450 days, valid reported shares
and two source closes within one cent. Require observed volume discrepancy
at most 0.1% and daily price, adjusted and cash reinvestment discrepancies
at most 5 bp. Exclude recorded factors between share date and archive end.
This price-basis check is retrospective. Require agreement on the same
accession's annual US-GAAP cash flows and outstanding shares in SEC
Companyfacts, with a dated common share count from the cover within 10%.
No amended period can re-enter. Refuse ambiguous evidence.

Use the existing five-year DCF and numerical reverse-growth solver.
CFO minus cash purchases of PP&E approximates equity cash flow only
assuming zero net borrowing. Use a 2% nominal growth path and terminal
growth, with 8%, 10% (reference), and 12% required equity return scenarios.
These are assumptions. Compare the implied growth at a given close to
the scenario and test a one-year cash forecast vs a flat cash forecast
on the first subsequent original filing for a full new fiscal year.
Only use periods ending after the estimate date. Report gaps and errors,
no estimated cost of capital or price target. Cross-checking two SEC
representations cannot independently verify source accuracy.

## H5 and actions

Do not refit or tune the previous annual expanding predictions. Compare
paired squared errors on identical months. Also recalculate H5 downside
from the legacy archive's adjusted prices. Use full reconciled prior
20-session windows, the entire subsequent calendar month and separate
filters for lookback and outcome. Show calendar-time HAC(6) intervals only
with 12 or more measured months, plus separate 2015–17 and 2018–21
origins, leave-one-year-out and industry exclusions. These are repeated
diagnostics. Hypothetical prices and execution costs are separate fields.

On the previous first choices with a valid H5 prediction, compare cash,
full stock, market, the same bounded allocation using the controls-only
forecast and the augmented forecast, and a market proxy with the same
gross exposure or the same 20-session ex ante volatility. Cap stock weight
at 25%. Target predicted worst-day loss of at most 0.5% of starting NAV.
For positive predicted loss, use min(25%, 0.5% / loss). Otherwise flag
the invalid forecast and hold cash. The matched market volatility control
can invest up to 100% without borrowing. Report any infeasible match
instead of using a different comparison. Use 10 bp per side of risky
capital, with zero and 25 bp as sensitivities. Risk-neutral cash earns
the historical RF proxy. Model a separate round trip each origin, no
continuous NAV or same-close execution claim. Report paired differences,
downside relative to cash, missed gains and realized budget breaches.
This is an error analysis, not an allocation recommendation.

All results remain NO_ACTION. Public tests must never require a private
feed or emit a row of licensed market data.
