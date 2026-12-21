# EXP-003 protocol v1 | frozen before computing EXP-003 outcomes

Base 40d1251, EXP-001 pinned private inputs. No refitting. Prior EXP-002
already explored 2020–24. This is a chronological replay, never a fresh
holdout. Reserve the first 12 complete calendar months after protocol
registration for an independent forward test. Require fresh point-in-time
snapshots, a second price provider and all 12 months before scoring it.
Do not select a replacement strategy based on replay returns.

2020–22 history for initialization. Use signals at the last session of
each month Dec 2022 through Nov 2024. Execute at next open, mark through
Dec 2024 close, no artificial terminal exit. All runs are historical
counterfactuals only, even when eligibility is blocked. No routing.

Primary test: 126-session positive total return vs passive holding.
Three separate 25,000 USD cash sleeves (AAPL, MSFT, NVDA) and 25,000
idle, no borrowing or shorting. Each active sleeve invests up to 99%
of its own cash when flat and eligible, exits entirely on failure.
No rebalancing across sleeves. Require trailing 126-day empirical ES95
<= 6% per active name at each review. Thus planned weights at review
use a conservative 1.5% aggregate ES budget, 25% name cap and 75%
gross cap (apply proportional scaling to target weights if needed).
Track realized exposure drift separately. Passive sleeves enter once.
Zero cash yield, 10 bp per side including friction, same units for both.
Compare terminal marked wealth net of fees, drawdown, missed gains and
avoided losses. No optimization. Unverified data or drift blocks action.

Secondary hypotheses: higher earnings yield, ROA, annual net income
growth and 126-session momentum each predict higher next-month total
returns. Use annual SEC filings available before the signal and 3-name
top-minus-bottom spreads, next open to subsequent first open, final
month to last close. Report gross spreads, HAC lag 2, two-sided tests
and Holm correction across all four at 5%. No factor selection or
trading based on these tests. Small selected universe, no causal claims.
