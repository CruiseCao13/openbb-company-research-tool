# US panel v1 | freeze before examining hypothesis outcomes

Use 2010–21 as retrospective research only. Quarantine 2022–24 in these new
feeds. Those years have been seen elsewhere, so only a future independently
captured cohort can be genuinely prospective. No orders, approvals or tuning.
Exclude AAPL, MSFT, NVDA from the issuer study. Retain historical removals,
unknown mappings, stale or incomplete securities and missing outcomes in
coverage counts. Do not equate index removal with delisting. Reconstructed
membership is dated, not a certified historical identifier master.

Form at each month end with the latest prior public annual statement (strict
date lag, no later amendments backfilled). Use dated S&P 500 membership
spells and exact SEC instance ticker hints, reject ambiguous mappings.
This link is provisional. Require a prior fiscal report no older than 550
days at observation. Cross-sectional ranks scaled to unit range. Regress
forward relative returns on each standardized rank separately controlling
for lagged 20-session return, trailing volatility, log assets and two-digit
SIC industry effects where identified. Retain months with >=30 complete
companies, aggregate monthly slopes with Newey-West errors (6 lags, 12
for annual). Conservative 10 bp one-way hypothetical cost. Omit inference
below 12 usable months. Show industry, market and cash comparisons. No
imputation of missing terminal returns. H1/H2/H5 use next calendar month,
H3/H4 next 12 months. Adjusted close to adjusted close for predictive
diagnostics only, no same-close executable profits. Train on completed
labels only, expanding annual folds from 2015, compare augmented model
against controls alone. No optimizing on test folds. Aggregate outcomes
with date, industry and missingness sensitivity. Six-slot Holm correction
(unavailable tests count as p=1). Require expected sign, interval excluding
zero, adjusted p<.05 and out-of-time gain to consider further validation.
Reverse significant effects contradict the directional claim. Otherwise
insufficient evidence. No discovery authorizes deployment.

1. Activity. Null incremental slope <=0. Higher log ratio of median dollar
   turnover proxy over last 20 vs preceding 60 days predicts relative
   gains conditional on a prior decline. No investor sentiment label.
2. Holdings. Null slope <=0. Latest disclosed quarter-on-quarter fractional
   share increase of a single filer predicts relative gains. Require
   consecutive same-security observations with timestamps. No net flows.
3. Cash generation. Null slope <=0. Equal mean ranks of FCF/assets, cash
   accrual quality (CFO minus net income)/assets and negative liabilities/assets
   predict higher annual relative returns. Separately audit operating profitability.
4. Value. Null slope <=0. Higher book equity divided by estimated market
   capitalization predicts higher annual relative return. Require common
   share units and compatible price basis. No intrinsic-value equivalence.
5. Liquidity. Null slope <=0. Higher median absolute daily return per unit
   of dollar volume over 20 sessions predicts greater next-month downside
   (negative worst daily return). Without spreads or realized fills,
   the actual cost claim remains untested regardless of this proxy.
6. Risk. Null net certainty-equivalent increment <=0. Auxiliary 49 French
   industry portfolios, 2010–14 initialization, 2015–21 monthly forward
   evaluation. Long-only inverse prior 12m volatility vs equal weights,
   cap 75% gross, RF idle, 10 bp one-way drift-aware cost. Compare equal
   gross and separately matched ex ante covariance volatility (primary).
   Monthly excess mean minus 1.5 variance. Six-month moving blocks, seed
   481, 2000 replicates, 95% interval and two-sided centered bootstrap p.
   FF5 HAC lag 6. Supplementary VW high-low OP and BE/ME quintile spreads.
   No substitution of industry findings for stock-level evidence.

## Eligibility amendment before stock regressions

Inspection of the identifiers revealed noncolliding ticker hints associated
with a different issuer (e.g. SCG). A unique filename prefix alone is unsafe.
Require an additional prior 13F issuer-name **and** price match on the
same spell and CIK, no older than 550 days, not withdrawn, before inclusion
in primary stock tests. Require the SEC original annual period within 550
days, available during the spell and no unresolved same-day key ties.
Withdraw a financial observation following an intervening amendment of
the same period until a new annual period. Use the latest disclosed manager
quarter globally for H2, censor at either amendment. No H1–H5 results have
yet been inspected. These rules narrow the estimand to a selected
name-and-price-matched large-cap panel and may exclude many failed names.
Holdings already needed to establish identity imply H2 is especially
conditional. Retain diagnostic counts before filtering. Test removal of
windows with observed >5 bp return discrepancies, never treat unaudited
rows as verified. Do not let index exits roll onto another issuer. Flag
truncated outcomes, do not extrapolate terminal wealth. For H4 use only
contemporaneous positive common shares and legacy close on known archive
basis. Undo split scale from share date to legacy archive end using simple
reported split factors. Quarantine nonstandard factors and mismatches.

## Implementation details locked before issuer outcome analysis

Discard H4 observations with reported common shares below this manager's
shares on a consistent split basis, or book equity above total assets.
A reported SYK total of 378 shares triggered the check. Do not rescale
suspect units. Differing share dates make the floor a screen only.
Use the split-normalized close plus same-series cash per share, divided by
prior close, chained through complete windows. An unrecorded distribution
contributes zero in this diagnostic, never evidence of no distribution.
Also flag observed volume discrepancies above 0.1%. Screen known issues
in sensitivity analysis only. No inference that unobserved pairs match.

Rank only at origin, before outcome availability filters. For inference
demean within month and SIC2, omit singleton industries and require 30
informative firms per month. Use calendar-spaced HAC even with missing
months. For prediction fit pooled rank controls plus industry indicators
on available prior outcomes from at least six origin months. Require 30
eligible signals at forecast origin. Use relative MSE reduction vs controls.
Report the sign, size and uncertainty of any contrary evidence as well.
Factor diagnostics on H1 and H2 use gross next-month top minus bottom
quartile returns. These are additional descriptions without discovery tests.

Secondary joint log uses observed activity on declines, share changes,
cash score, book/market, impact and the same controls. Center ranks,
record missing indicators and set unavailable channels to neutral.
Compare the two highest scored, half size, market and cash using training
residual percentiles for uncertainty, no replacement of missing outcomes,
and a constant 20 bp round-trip illustration per unit risky investment.
All comparisons here are historical. No actionable forecast.

## Identity audit, before issuer statistics

Use the SEC documents in transitions.csv exclusively for retrospective
data-quality exclusions. Censor labels crossing an identified merger or
share-class break. Quarantine old issuer or class from effective date.
For same-CIK CCI and XRAY require a subsequent quarter mark with a changed
class identifier before re-entry. Merger dates are conservative boundaries,
not asserted CUSIP change timestamps. Some supporting filings were later,
so this cleaning is retrospective and cannot be a live signal.
