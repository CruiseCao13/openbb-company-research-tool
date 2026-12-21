# Decision evidence | baseline 73a9f65

The consolidated CLI exposed status and replay but no integrated evaluation
of business cash generation, financial resilience, valuation, trading activity,
capital flows and liquidity. Add one decision path, keep existing calls and
frozen experiments intact. No personalized values, live quotes or orders.

Freeze this falsifiable diagnostic before computing results. Does unusually
high trading activity add information to a price decline about relative
next-month recovery? Use all 24 completed months of 2023–24 in the previously
seen three-stock panel. Last close of prior month fixes evidence. Condition on
a negative 20-session total return. Split on the median close-times-volume
over those 20 sessions exceeding its prior 60-session median. Use a next-open
to following first-open total-return index, final month to last close.
Subtract contemporaneous equal-weight return across all three. Compare
mean relative returns in the two groups. No alternative thresholds, fees,
tuning or trades. Resample whole calendar months with replacement 5000 times
(seed 1120), retaining same-month dependence. Report empty groups and
unidentified estimates. No claim of causal identification, serial
independence, predictive validation or representativeness.

Volume and price-volume proxies measure activity. Neither measures sentiment
directly, identifies the buyer nor recovers subscriptions, redemptions or
aggressor direction. Delayed reported holdings are a separate observation.
A shortfall against a benchmark is a counterfactual gap, not a realized loss.
The research output must expose missing evidence, keep personal safety
constraints unknown and block all execution. No opaque weighted score.

## Reproduce from the integration branch

    python -m pip install -r requirements-exp004.txt pytest
    python -m pytest -q validation/test_decision.py
    python -m research assess --snapshot "$SNAPSHOT" --external "$EXT" --output "$NEW"

Use CPython 3.12. SNAPSHOT is the private EXP-001 input from EXP-002.
EXT is the EXP-004 capture with optional q2 from Vanguard accession
0001104659-24-088892 (https://www.sec.gov/Archives/edgar/data/102909/000110465924088892/infotable.xml).
Do not publish vendor rows or the generated decision.json and activity.csv.
Without EXT, external checks and holdings are explicitly missing. Validate
the fixed US snapshot at 2024-12-31 close only. Public tests use synthetic
records. No portfolio state, personal limits or broker credentials are read.

For each issuer, select the annual statement plus current cumulative
quarterly flows minus the same prior-year period, with SEC acceptance,
issuer, unit, period and accession checks. The NVDA investment tag includes
intangibles. Price times last disclosed common shares approximates market
equity. It excludes subsequent dilution. Reverse the existing five-year
discounted cash flow formula on a simplified equity cash proxy assuming
zero net borrowing, no cash adjustments, discount rates 8/10/12% and
terminal growth 2.5%. This is a sensitivity exercise, not a price forecast.
A null root means nonpositive proxy or no solution in [-99%,300%].
Current ratio below one and conversion below one are review flags only.
Neither establishes insolvency or low earnings quality on its own.

Trailing daily risk uses 252 returns. Reference risk uses the frozen
126-day methodology and a hypothetical 25% allocation to each stock,
25% idle. Values apply to that basket only. Manager balances are Q2 and
Q3 ordinary shares for one filer. No intervening splits in this panel.
Do not generalize share deltas across corporate actions. A rise in
turnover cannot identify investor mood, trading side, flow or intent.
Median absolute return per USD million is a price-impact proxy and cannot
replace executable spread or depth. No personal safety rule is inferred.

Reused core finance, SEC, EXP-003 index bars and EXP-004 evidence and
risk checks. SciPy Brent solver, NumPy resampling and pandas panel
operations use the existing EXP-004 environment and licenses. No new
dependencies. The diagnostic in protocol 326f4f4 found 7 high-activity
and 12 ordinary declines. High minus ordinary averaged -1.66 percentage
points, percentile interval [-5.66, 2.19], with 4999 defined resamples.
The remaining 53 observations were not declines. Historical data and a
selected panel cannot establish a generalizable trading advantage.
