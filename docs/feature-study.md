# Which inputs improve a 21-session distribution?

This is a retrospective comparison on the existing nine issuers. The primary contrast is the full model against the expanding historical frequency on matched ticker-dates. The two primary losses are binary Brier and normalized four-band RPS. Binary and four-band log scores are secondary. The 2020–2026 evaluation interval was already present in an earlier archive analysis. It is not a fresh holdout.

## Fixed design

- Reuse the same calendar, share accounting, signal cutoff and 21-session target as the [historical replay](evaluation.md). Use only the observed portion of 2026. Keep SPY out of the target universe.
- For each calendar year from 2020, fit once using only outcomes ending before January 1 of that year. Purge outstanding targets. Require at least 63 non-overlapping training periods. Each signal date has equal total weight, scaled by 1/21 to limit the influence of overlapping windows in the penalized fit.
- Use an L2-regularized multinomial logit, four logits, a shared intercept vector, separate issuer indicators, unit slope penalty and half an intercept-only observation per class. Standardize continuous predictors on the weighted training sample. Bound standardized values at five standard deviations. Do not tune by test performance.
- For market conditions use SPY's trailing 63-session compounded return and log realized volatility. For issuer volatility use log realized volatility over 21 and 63 sessions. Volatility is the sample standard deviation of daily log total returns, in daily units. Include the signal close. No forward price enters these inputs.
- Compare issuer-only, market-only and volatility-only extensions of the issuer model with their combination. Compare the full model with four variants each omitting one block. All fitted models use the same complete cases in training and testing. The second, price-only panel omits both accounting inputs and retains the larger eligible population.
- Include a diagnostic that preserves the historical loss probability but uses the full model's conditional frequencies within each direction. Its direction scores must match history by construction. This isolates the added information in severity.
- Keep the prior six-block and shrinkage predictions as controls. Use the full underlying panel for the expanding baseline, taking only outcomes matured by the signal. Report identical test dates per comparison, partial coverage by ticker, last four calendar years, yearly results and uncertainty from non-overlapping periods. No model becomes the live default from this study.

## Accounting and value inputs

The [filing reader](../research/core/fundamentals.py) joins the pinned filing index to Companyfacts using CIK, accession, original filing date and fiscal year-end. Only 10-K filings dated strictly before the signal qualify. A reported date is a conservative daily availability proxy. This archive cannot establish what any vendor showed intraday. Conflicting facts, amended periods, unusable units and missing latest filings are excluded when visible in the filing index. There is no fallback to an older valid filing when newer required facts are missing. The latest statement must be within 400 days of filing and 500 days of the fiscal year-end.

- For the accounting change, divide annual parent net income by year-end total assets and subtract the same ratio for the preceding consecutive fiscal year. This differs from return on average assets. When only consolidated profit and noncontrolling interest are tagged, subtract the latter. If this disagrees with reported parent profit, exclude the observation.
- For the valuation proxy, divide parent net income by approximate common equity market capitalization. Use the 10-K cover share count on the archive's split-adjusted share basis times the corresponding signal close. Later split factors serve only to cancel the same adjustment embedded in past closes. A unit test doubles shares and halves the price to check invariance. Cover shares can be stale. Preferred dividends are not deducted. This differs from a diluted EPS yield, especially for issuers with preferred stock.
- A filing may generate many daily observations. Counts of stock-dates do not measure independent filings. The [SEC data guide](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) explains the source filings and extracted facts. The local Parquet captures are third-party archives.

## Run without external calls

Use the [monitor environment and pinned inputs](development.md#replay-the-historical-study). Use the repository root, set OPENBB_ARCHIVE, and set OUT to a new private path outside both Git and the archive. The study requires Python 3.13, the installed monitor extra and no additional packages. The numerical fit uses [SciPy 1.17.0 L-BFGS-B](https://docs.scipy.org/doc/scipy-1.17.0/reference/optimize.minimize-lbfgsb.html) under SciPy's BSD license.

```sh
umask 077
python -m examples.feature_study --out "$OUT"
python validation/verify_features.py "$OUT/price.csv"
python validation/verify_features.py "$OUT/matched.csv"
```

Use `--prices-only` to omit financial statements and the matched panel. Verify that the reference row digest matches the archived reconstruction. Input digests, calendar and the original eligibility checks are fixed. The new analysis does not change the historical ledger, capture service, MCP permissions or trading settings.

Read `diagnostics.json` for fold cutoffs and eligibility. Use `price.csv` and `matched.csv` to audit the forecasts locally. Preserve the files privately. Neither file is a live record.

| Key | Comparison |
| --- | --- |
| climate | Expanding history using all eligible original issuers. Uses only outcomes through each signal close. |
| cohort | Sensitivity using expanding history restricted to financially eligible observations. |
| primary6 and shrink18 | Frozen formulas from the prior study. |
| issuer | Intercepts for the issuers, without market or financial features. |
| market and volatility | The issuer model plus the named block alone. |
| prices | Both market and issuer volatility blocks. |
| full | All four blocks and issuer indicators on the matched sample. |
| omit_* | Remove just the specified block and refit. |
| severity | Keep the historical loss probability. Split each direction into its two bands in the ratio predicted by the full model, or by prices for the broad panel. |

Compare full with prices **inside matched** to measure the joint financial increment. Both fit on the same dates there. The broader price sample includes additional training years, so comparing across panels confounds features with training history. A positive paired improvement means smaller forecast loss. See [score definitions and uncertainty](evaluation.md#reading-the-diagnostics).

Two additional diagnostics check sensitivity. The cohort reference rebuilds the expanding benchmark after exclusions. The rotation check repeats the greedy non-overlap calculation starting at each of the first 21 eligible origins and reports the range of raw improvements against climate. These starts share observations and are not independent replications. Rolling observations, retrospective archives, unequal issuer coverage and repeated model comparisons limit any claimed advantage. The independent verifier recomputes scores and the Bartlett variance using rolling sums. Direction scores for the severity control match the baseline by construction. Floating-point residuals near zero have no inferential meaning.
