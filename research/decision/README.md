# Conditional review v1 · UNVERIFIED · NO_ACTION

The only new computations made for this release were private data preparation.
The valuation, inference, accounting and veto logic have not been run locally.
No current price, suitability, real transaction cost or predictive edge is
established. The previous workflows, research commands and evidence are intact.

## Entry points

Keep every input and output outside the checkout. Install requirements-review.txt
in an isolated environment. The versions are proposed, pending validation.
DATA is the root of the new private data release. SNAPSHOT is snapshot/ from
the b6cbd9d integrity archive. Paths below describe future offline use.

    python -m research valuation --snapshot "$SNAPSHOT" --drivers "$DATA/drivers/drivers.parquet" --output "$VALUES"
    python -m research review --data "$DATA" --snapshot "$SNAPSHOT" --bundle "$CASE" --output "$RECORD"

Use fresh destinations. The first command does not run during a decision
review. Only estimates.parquet can enter the second command. Put it in CASE
when available. The decision command writes record.json, with policy, input
digest, source hashes, assumptions, evidence, counterevidence, alternatives
and vetoes. Invalid inputs can leave an empty alternative set. No trade
request, simulation switch, broker endpoint or unlock flag exists.

## Inputs

* The strict case.json schema is available from
  research.decision.Case.model_json_schema(). Use actual dated private inputs.
  The record remains blocked if inputs are absent. Never fill an unknown with
  a profitable example. Case keys, arrays and stress maps use identical
  share-class IDs, including an explicit zero for each unheld asset.
* as_of is the review date. observed_on is the latest completed XNYS session
  strictly before it. horizon_end is a single later date for all scenarios.
  Dates are ISO market dates. history_source and assumptions_source identify
  the sources. A case is a retrospective exercise through 2021 only.
* issue is a spell ID from the previous panel or the provisional CIK:CUSIP
  from the additional cohort. Include the exact cik, accession and price in USD.
  benchmark is another asset already present in the book. No ticker-only
  join or substitution across the two samples. Quarter-end 13F marks do
  not establish an anchor price. Missing or stale originals remain blocked.
* current contains risky weights before costs. Uninvested NAV is cash.
  add_weight is the same positive incremental allocation from cash for
  buy and market. reduce_fraction applies to existing shares. Sell closes
  that one sleeve. Hold retains it. Wait leaves cash unallocated and other
  exposures intact. They coincide when the position already exists.
  With no existing position, holding, selling and reducing are unavailable.
* scenarios contains named alternatives, positive probability summing to one,
  complete horizon simple total returns by asset in returns, and cash return
  in cash. These are explicit assumptions. They never come from frequencies
  of DCF draws or 13F changes. A total variation probability_radius bounds
  the possible mean shift by the scenario range times that radius.
* one_way_bps is an explicit cost assumption per dollar of absolute turnover.
  median_dollar_volume and participation_cap limit one-session notional.
  Price impact is a risk diagnostic. It cannot supply fills or slippage.
  market_condition names a scenario in stress. Include gap and illiquidity
  shocks, uncertainty_margin, sessions and daily_returns. The last two
  require at least 126 contiguous completed XNYS sessions. The 21-session
  cohort labels cannot stand in for that history.
* budgets follows [assess_risk](../risk/review.py). Include emergency and
  committed cash, NAV and loss capacity in USD. The reviewed stock is
  additionally capped at 25% of NAV and 0.5% standalone ES contribution.
  Stricter inputs prevail. These limits cannot bound the next realized loss.
  Optional previous_target can identify drift consistent with unchanged
  holdings. A correction is a budget diagnostic, pending costs and fills.
  Optional edge accepts only the [synthetic binary contract](../risk/edge.py).
  Its lower probability bound and constrained fraction cannot set exposure.
* Optional panel.parquet and matched.parquet follow the dated
  [statistical contract](../statistics/README.md). Supply externally screened
  monthly data with documented information and outcome clocks. The quarterly
  cohort does not satisfy that design. Both forecast types share the same
  primary inference, matching and multiplicity family. The state of all six
  slots is evidence only. Weak or missing increments remain vetoes. Activity
  cannot measure sentiment, holdings cannot establish flows, and H5 only
  concerns downside. No score combines these observations.

## Reading the record

Every alternative uses the same case. Net return equals risky payoff plus
residual cash payoff less assumed cost, relative to the initial NAV. Utility
is expected log terminal wealth divided by initial wealth inside the log.
A possible zero terminal balance gives unbounded downside. Loss mass is
conditional on assumed scenarios. Market opportunity cost is the positive
expected return gap against the same incremental benchmark purchase.
It remains undefined when that purchase lacks funding. Comparisons include
blocked alternatives and never rank them as suitable actions.

The independent risk review runs before and after hypothetical funding.
After costs it re-marks NAV, remaining loss capacity, cash floor, drawdown
and weights. Additional checks include immediate costs in the original
loss budgets. An ES ceiling from the risk module is conditional on the
marked book. It does not include the costs of a further correction.
Vetoes can only accumulate. A low price cannot cancel a hard constraint.

research.execution.outcome accepts a later complete same-horizon return
vector and an observation date. It preserves the hashed ex-ante record and
separately measures net return, forecast error and realized market gap.
Do not infer decision skill from one outcome. This accounting uses assumed
instantaneous marks, with no executable price or fill model.

## Reuse and release boundary

The existing Python finance, evidence, valuation bridge, risk budget, Kelly,
ranking, Holm and HAC implementations remain authoritative. The earlier
three-stock book and fixed-fee industry ledger cannot represent a named
portfolio with user-specific cash limits and common pre-cost increments.
No existing experiment, test fixture, result or homepage was replaced.

[LEAN](https://github.com/QuantConnect/Lean) is an Apache-2.0 candidate for
a later execution adapter. Reviewed the v2 documentation for
[security identifiers](https://www.quantconnect.com/docs/v2/writing-algorithms/key-concepts/security-identifiers)
and [corporate actions](https://www.quantconnect.com/docs/v2/writing-algorithms/securities/asset-classes/us-equity/corporate-actions).
A future adapter needs a pinned engine version, separately licensed data,
a dated ID crosswalk, map and factor histories, a single adjustment convention,
next-session fill and fee evidence, and portfolio reconciliation. No LEAN
binary, package, dataset or API is connected. No integration tests were run.

Pending release gates include independent source and settlement review,
clock and cost reconciliation, Python/R replication, prospective validation,
and separate paper-execution authorization. No check can authorize real
trading in this implementation.
