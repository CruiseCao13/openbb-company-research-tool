# Priceable sample selection diagnostic

This retrospective comparison is specified after seeing the 50 complete
decision paths and before measuring the excluded group. It is a check on
sample composition. There is no new decision model or untouched test set.

1. Use the 1,226 original issuer-dates and the five unchanged formation
   manifests. Keep a separate diagnostic control group drawn only from
   unpriced_or_forecast_unavailable and no_bounded_path exclusions. These
   observations have an annual history and passed the same historical quote
   checks. No valuation or decision is assigned to them. All 53 sealed
   observations remain in the initial selected group.
2. Apply the original next-close clock and 21-session outcome check to
   controls. Keep all missing or disputed outcomes in the denominator and
   record the reason. Reuse selected outcomes without reopening decisions.
   Exclude neither negative observations nor extreme returns. No settlement
   or split imputation is permitted.
3. On each date with both groups, compute the difference in their mean
   stock returns including cash distributions reinvested at close. Report
   selected minus control, equal-weighted over common dates, with a one-lag
   HAC interval and leave-one-date-out sensitivity. Also report unpaired
   means, equal-date market-relative returns and the share with losses.
   Use base R on private prices and distributions to check the return bridge
   and contrast independently. No screening rule changes follow this test.
4. Limited dates, repeated names, current ticker and industry restrictions,
   market source dependence, incomplete identity histories and asymmetric
   outcome availability prevent attribution to valuation skill. Similar
   returns cannot establish the absence of selection bias. NO_ACTION.
