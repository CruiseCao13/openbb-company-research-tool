# Evaluating 21-session forecasts

The question is whether a frozen distribution assigns more probability to the outcomes that eventually occur than a simpler forecast could have done. The primary measures are the Brier score for losses and ranked probability score for the four return bands. Keep both outcomes visible when they disagree. These measures do not estimate trading profits.

## Manual protocol

Use Python 3.13 with the [monitor extra](../README.md#installation). Set ROOT and LEDGER to separate private directories outside Git. Use a new ledger for each watchlist or protocol change. Set SIGNAL to the latest completed XNYS session in ISO format. Never reconstruct missed registrations.

```sh
umask 077
export OPENBB_WATCHLIST="$PWD/examples/probability-watchlist.json"
mkdir -p "$ROOT" "$LEDGER"
openbb-research probability-capture "$ROOT/$SIGNAL" --signal "$SIGNAL"
openbb-research probability-register "$ROOT/$SIGNAL" --ledger "$LEDGER"
```

Only capture contacts the provider. It makes one pass. Inspect failed captures and preserve missing observations. Each registration returns a new **head**. Keep it independently with evidence of the time. For the next date, repeat capture with a fresh SIGNAL and supply the previous HEAD during registration. Use the latest HEAD for evaluation.

```sh
openbb-research probability-register "$ROOT/$SIGNAL" --ledger "$LEDGER" --head "$HEAD"
openbb-research probability-evaluate "$ROOT" --ledger "$LEDGER" --head "$HEAD"
```

- Register after the 30-minute post-close delay and before the next open. The output states the actual target dates. The first target close is the next session. The last is 21 trading intervals later.
- Capture and register the exact maturity session as well. No scheduler does this for you. A missing maturity stays missing even if a later snapshot exists. An incomplete registration still advances the ledger, including when no equity qualifies and the command returns 2. Save the new head. A failed append returns FAILED without a new head.
- Check calendar, issuer identity, receipts, complete scheduled prices and the original forecast on replay. A reported zero cash event invalidates affected new windows. No event means zero cash. Do not impute a missing close or substitute a lagged estimate. Outcome windows need all 22 closes. The [price basis](probabilities.md#snapshot-contract) remains split-adjusted with cash reinvested.
- Evaluation reports pending and mature origins, possible and scored equity counts, individual failures and paired benchmark coverage. Exit 2 includes insufficient evidence, such as an entirely pending ledger. Read the JSON status. A successful computation still has limited market data quality.
- The ledger links successive files using the preceding file digest. An independently kept tip detects edits, gaps and truncation. Local clocks and local hashes cannot establish capture time or provider authenticity independently. Preserve the raw data and off-device timestamps privately.

## Comparators and candidate

The [original model](probabilities.md#read-the-estimates) remains fixed. `primary6` assigns each return band probability (count + 0.5) / 8 from six blocks ending at the signal. Values at −10%, 0 and +10% belong to the higher band. SPY stays outside the equity sample.

| Name | Information available at each origin |
| --- | --- |
| uniform | 25% per band, giving a 50% loss probability |
| history18 | The same issuer over 18 blocks with the same prior |
| market | SPY over six blocks, used as a forecast for the equity |
| peers18 | Equal mean of at least three other eligible 18-block forecasts, excluding the issuer and SPY |
| past_frequency | Expanding band frequencies after at least 30 settled non-overlapping periods, with 0.5 initial count per band |
| shrink18 | Candidate averaging history18 and peers18 with fixed equal weights. Both must exist |

The candidate reduces the influence of any one recent block. Companies may have very different risk profiles, so pooling can hurt. Report the candidate separately, with a direct matched comparison against primary6. Never replace the primary model after looking at the outcomes.

The expanding reference is reconstructed chronologically from the same immutable ledger. Only outcomes ending by the signal close enter its counts. Each retained period contributes one unit, divided across the equities with observed outcomes. A current outcome and all later ones are unavailable to this calculation. References with missing inputs are omitted on that date. The [single-report replay](probabilities.md#score-a-mature-origin) cannot establish an expanding history.

## Reading the diagnostics

All four scores are losses. Smaller is better. There is no weighted composite that can hide deterioration in one of them.

| Measure | Definition | What a poor result suggests |
| --- | --- | --- |
| Brier | Squared difference between loss probability and the realized loss indicator | Inaccurate downside probabilities |
| Binary log loss | Negative natural log of the probability assigned to the realized direction | Excessive confidence in the wrong direction |
| Normalized RPS | Average squared cumulative probability error at the three band cutoffs | Too much probability far from the observed band |
| Band log loss | Negative natural log of the probability assigned to the realized band | Failure to assign enough mass to the actual outcome |

For a flat outcome with forecast (0.125, 0.125, 0.25, 0.5), the Brier score is 0.0625 and RPS is (0.125² + 0.25² + 0.5²) / 3. The third band is observed. No clipping is needed because the priors give every band positive mass.

The implementation compares each pair on identical ticker-dates, averaging first across issuers and then across dates. Improvement is reference loss minus model loss. Skill divides this improvement by reference loss. A zero denominator gives null. Report the actual paired counts. For calibration, compare mean predicted and observed loss frequencies in five equal-width bins. The Murphy decomposition applies to bin means. The report separately gives the residual to the original Brier score.

Daily origins overlap. For an additional uncertainty check, retain the earliest available target and then the next whose start is at or after the previous end. Select periods before filtering for each reference. The descriptive 95% interval uses the retained mean difference, Bartlett Newey–West variance and floor(4(n/100)^(2/9)) lags, starting at 30 paired periods with variation. The interval and full daily point estimate use different samples. Gaps are treated as adjacent observation indices. Dependence, selection and multiple comparisons limit inference. No promotion or significance decision is automated.

## Reproduce the historical diagnostic

Use the [pinned archive](development.md#replay-the-historical-study) and a new private path OUT outside the archive and Git. Python 3.13, DuckDB 1.4.3 and exchange-calendars 4.11.1 were used. The [script](../examples/evaluate_archive.py) checks the three Parquet digests and verifies the 2025 AAPL and SPY returns.

```sh
python -m examples.evaluate_archive --out "$OUT"
```

Inspect audit.json for exclusions, rows.json for paired records and scores.json for the full panel, complete dates, recent years and issuer slices. The audit uses a common 18-block history and usable market reference. The expanding benchmark always uses the full prior panel even when reporting slices. Off-calendar and nonpositive payout records invalidate affected windows. A later archive, selected survivors, uneven issuer coverage and shared shocks prevent interpreting this replay as a prospective trial. Keep these outputs out of the registration ledger.

## Method references

- [Gneiting and Raftery, Strictly Proper Scoring Rules, Prediction, and Estimation](https://doi.org/10.1198/016214506000001437)
- [Calibration curves and score decomposition](https://scikit-learn.org/stable/modules/calibration.html)
- [Bartlett weights and HAC lag convention](https://www.statsmodels.org/stable/generated/statsmodels.stats.sandwich_covariance.cov_hac.html)

The [scoring module](../research/core/evaluation.py) uses Python's standard library. The [hand calculations](../tests/test_evaluation.py) and [offline recording fixtures](../validation/monitor/test_registration.py) run without market access.
