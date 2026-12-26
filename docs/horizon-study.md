# Direction, relative performance and downside over five horizons

This is an offline historical experiment. It uses a fixed September 2019 ownership roster, with annual model fits and separate evaluation issuers from January 2020. It does not create a prospective record or change any default forecast. The time period overlaps previous experiments.

## Run locally

Use Python 3.13 and the [monitor installation](../README.md#installation). Set OPENBB_ARCHIVE to the [private archive](development.md#replay-the-historical-study). The study reads the existing four pinned price, dividend, split and filing files. It also needs the authorized 2019 holdings extract from ZipLime/institutional-portfolio-13f on Hugging Face, revision 507865d4146bd983d90999ab4bfcc9f6c0532a1e, path data/holdings/knowledge_year=2019/part-0000.parquet, stored as holdings/2019-holdings.parquet. Its SHA-256 is pinned in the [reader](../examples/horizon_panel.py). No downloader runs. Choose two new private output paths outside Git and the raw archive.

```sh
umask 077
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
python -m examples.horizon_study --out "$OUT"
python -m examples.horizon_study --exclude-splits --out "$STRICT"
```

Both runs write roster.csv, split_review.csv, one forecast Parquet per horizon, and summary.json. Keep all outputs private. The summary separates computation, partial input quality, reference, coverage and diagnostics. The second run refits after quarantining every observed equity split. Its coverage changes, so compare the conclusions rather than subtracting the scores across runs.

## Population and clock

- Start with high-confidence, non-option common-share records from the quarter ending September 30, 2019 with non-estimated acceptance before January 1, 2020 UTC. Require one-to-one ticker, CIK and CUSIP within the distinct candidate keys. No portfolio values enter the fit. Keep the exclusion ledger. The provider's security mapping was assembled later.
- Match prior ticker and issuer filings, require the same CIK on a 2019 10-K and a usable December 31 quote. An issuer's first eligible 126-session history starts after its first matching filing. Block subsequent use after a conflicting filing or 21 consecutive missing or invalid quotes since 2020. Neither a ticker match nor a filing proves security continuity. The archive misses former listings and terminal settlements. Missing or incomplete targets remain unknown.
- Split issuer IDs deterministically by the low bit of the first SHA-256 byte of the ten-digit ASCII CIK. Even trains, odd tests. The pre-2020 backfill of training issuers is conditioned on inclusion in 2019. Only SPY uses its own past for model fitting. It contributes one outcome per date regardless of panel size.
- Use XNYS sessions from January 22, 1999 through December 18, 2026. Sample every 21 sessions anchored to January 2, 2020, including for five-session returns. Enter at the next close. Compound 5, 21, 63, 126 or 252 intervals from that close. Stop each evaluation when the archive runs out of calendar time. A longer horizon has fewer eligible origins.
- Apply the existing [return basis](architecture/return-risk.md) and round terminal returns to 12 decimals. Reject duplicate dates. Quarantine bad quotes, zero volume, nonpositive payouts, malformed splits and off-session records mapped to the next scheduled mark. Do not shift a payment. Flag a possible split basis mismatch when the price ratio falls outside [1/1.30, 1.30] and multiplying it by the share factor brings its log closer to zero. This is a diagnostic heuristic. Quarantine the mark without repairing the price. No input window bridges a missing mark.

## Models and checks

The four independent events are SPY nonloss, stock nonloss, stock return strictly above SPY, and terminal stock return strictly below −10%. A decline during the holding period followed by a recovery need not be a terminal loss. These binary probabilities do not form a joint distribution.

The [models](../research/core/horizons.py) reuse the earlier weighted scaling and [scikit-learn logistic regression](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.LogisticRegression.html) with default L2 strength, L-BFGS and a free intercept. The development run used scikit-learn 1.10.0 (BSD-3-Clause), already included through FinanceToolkit. Refit each January using only outcomes ending before that year. Train and scale on training data alone, with standardized features capped at five standard deviations. Equal weights within a date sum to min(1, 21/horizon).

| Comparison | Predictors |
| --- | --- |
| history | Annual fit of the date-weighted event frequency |
| volatility | Stock daily log-return standard deviations over 21 and 126 sessions |
| relative | Volatility plus stock minus SPY cumulative log returns over 5, 21 and 126 sessions |
| full | Relative model plus SPY log returns and daily log-return standard deviations over 21 and 126 sessions |
| market task | Only the four SPY predictors |

Score each date equally using observed outcomes. Positive skill means a lower Brier score than the named reference. Also review log loss, yearly differences and risk groups ranked within each date before filtering unknown outcomes. Fixed 50% has Brier 0.25. The [descriptive interval](evaluation.md#reading-the-diagnostics) uses greedily spaced non-overlapping periods, requires 30 periods and does not adjust for the many comparisons. The two missing-label bounds use the least and most favorable Brier differences for every unresolved forecast. They cannot account for issuers absent before forecasting.

A secondary calibration diagnostic reuses the inspected test panel at 21 sessions. Use the second digest byte to split those issuers again. Fit a logistic regression on the full model log odds using only the even subset's outcomes matured before each year from 2022. Evaluate on the odd subset. Compare with unmodified probabilities, training history and the frequency on the exact calibration observations. This isolates a simple base-rate update. Do not select a live model or infer investment returns from this analysis.
