# Offline conditional research

This interface has no verified run or new financial result. It leaves the
historical panel protocol, inputs and published results intact. H4 has a new
estimand. The archived book-to-market finding supplies no evidence for it.
All output remains retrospective and **NO_ACTION**.

## Data contract

`contracts()` describes each of six slots. `evaluate(panel=None, *,
matched=None, model="linear", first_test_year=2015, holdout_year=2022,
as_of="2021-12-31", cost_bps=10.0)` accepts in-memory DataFrames. It returns
aggregate results, missing-input reasons and a fixed six-slot Holm family.
The two frames are optional independently. Neither is fetched automatically.

* Supply a dated, identity-screened panel with one observation per issuer
  and issue at a common monthly origin. Use the frozen panel's eligibility,
  identity, filing, share-unit and return-chain rules. Preserve origins with
  unavailable outcomes. Dates use market-local calendar days, as of close.
  No assumption of a fill at that close is made.
* `features_known_at` is the latest availability date of any required
  predictor, including financial releases and holdings. The caller must
  respect strict publication lags, revocations and amendments upstream.
  `excess1_known_at`, `excess12_known_at` and `loss_known_at` record
  availability of complete outcomes. Omit a date if unknown. Accounting
  period ends and mechanical horizon offsets cannot supply evidence of
  availability. Returns, losses and fees use decimal units.
* `attach_valuations(panel, estimates)` left joins the FCFF estimates by
  security, day, CIK and accession. Duplicate estimate keys are excluded.
  Rename colliding panel columns first. H4 accepts only `both` or
  `fcff_only` rows available by the origin, with finite scenario equity
  value and positive price on the same share and currency basis. Its
  predeclared signal is `fcff_per_share / price - 1`. A positive gap means
  the scenario value exceeds the price. Forecast assumptions may be wrong.
* H6 consumes the four series from the existing industry risk ledger with
  date-aligned monthly `RF` and actual outcome `label_known_at`. Use
  complete calendar month ends and the original 10 bp turnover charge
  already deducted in `net`. Ledger alignment and matching checks do not
  establish provenance or verify the historical weights from first principles.

## Estimation and limits

The always-sealed window begins in 2022 or earlier if requested. An earlier
as-of date further truncates the study. Within 2010–21, ranks are formed
before outcome filters. Each validation year uses only outcomes known
before January 1, from at least six distinct prior origins. These earlier
years were previously examined. Independent prospective validation is absent.

The baseline includes ranked lagged return, volatility, log assets and
training-sector indicators. Each alternative adds one signal on identical
rows. Linear forecasts use squared error. The optional logistic diagnostic
uses Brier loss and a return hurdle equal to two one-way cost assumptions
against an uncharged market benchmark. H5 is strictly a downside diagnostic.
Its event is a worst-day loss above 2%, equivalent to the archived 0.5%
contribution budget at a hypothetical 25% exposure. This is an arithmetic
threshold, with no model of a fill or probability calibration. Changing the
issuer cost scenario does not change H5 or the H6 ledger.

The forecast comparison reports pooled loss reduction and paired monthly
error differences, both issuer-weighted within month and equally weighted
across observed industry means. HAC intervals account for calendar spacing
and adjacent months. Sector balancing measures sensitivity to composition.
Missing exits, sparse groups and correlated shocks can still bias inference.
The cost-adjusted mean describes all scored pairs, with no selection of
trades. It does not measure strategy profitability.

Only the five continuous within-industry rank slopes and the matched
volatility CE contrast enter Holm. Unavailable tests occupy a slot at one.
Logistic events, secondary gross matching and forecast diagnostics add no
discovery tests. The numerical core reuses the frozen ranking, sector
design, HAC, Holm and matched block bootstrap plus the existing pinned
statsmodels OLS and binomial GLM. For the logistic reliability diagnostic,
requirements-review.txt adds scikit-learn 1.7.2 (BSD-3-Clause, unverified
in this branch). Its calibration_curve reports averages in nonempty bins
from five equal probability ranges on out-of-fold observations. Do not
infer calibration, fit a recalibration, or select cutoffs on these bins.
Inspect all failed folds and contrary effects. Choosing the best model,
window or cost assumption after inspection invalidates prospective claims.
