# Historical replication on a separate release

This exploratory extension uses conditional-review-v2 at cda18ec. It leaves both
the published eight records and the prospective WHR register unchanged.
The older history has been examined. No year here is a pristine holdout.
The first release uses sources.json, the published factor archive manifest
and the existing v2 policy hash. Raw data and issuer results remain private.

## Questions fixed before inspecting forecast or portfolio errors

* At the first eligible session for each original annual filing in 2015–19,
  compare the existing two-year CFO less capital expenditure forecast with the
  last reported amount. Require a positive starting proxy, contiguous history,
  and no intervening amendment known at formation. Score only exact FY+2 pairs
  observable before 2022. Report missing targets, mean and median absolute errors
  divided by starting cash, dollar MAE and issuer-cluster uncertainty. Nonpositive
  flat-minus-model mean improvement fails the descriptive hurdle. Report the
  broader filing sample separately from the portfolio sample.
* For decisions use the last XNYS close of March, June, September and November
  in 2015–19. Require the latest unexpired original, cover-share check, positive
  cash, a bounded valuation path and three consecutive unmerged original 13F
  marks from one manager. Each dated mark must match normalized issuer name,
  class, CUSIP, CIK and share units within the existing two-cent tolerance.
  Require the earliest report to predate the 126-return window. Reject ambiguous
  links, known share changes, splits, gaps and material return conflicts.
  Count each issuer once per date. Exclude AAPL, MSFT and NVDA as in the panel.
* Reuse the existing 252-session beta, capital bridge, scenario intervals,
  six 21-session blocks, portfolio veto, six counterfactuals, next-close
  mark and 21 subsequent sessions. Lock all origins before scoring. No
  terminal imputation. Report all outcomes and distinguish budget violations
  from execution blocks. Hold and wait can coincide.
* Evaluate loss-frequency Brier error versus 0.5. In a secondary expanding
  annual comparison predict 21-session equity losses from prior volatility
  alone, adding separately log illiquidity, valuation gap, turnover activity
  or the reporting manager's change in shares. Use standardized default L2
  logistic regression fitted only on earlier matured observations. Test years
  2017–19. Compare paired Brier errors on common rows. Equal-date HAC intervals
  (one lag) and Holm correction across four additions are exploratory only.
  Report posterior loss frequency under a Beta(1,1) prior as descriptive only.
  Short, correlated samples cannot calibrate a live probability.
* Count 0.5% stock contribution misses in compliant holds. Inspect opening
  gaps and nearby 8-K disclosure dates only after scoring. A nearby filing
  does not identify an earnings announcement or explain a price change.

## Limits

Issuer filings and acceptance times are reconstructed from SEC mirrors.
Unobserved amendments, updated feeds, symbol histories, current sector exclusions
and survivor selection remain limitations. A present-day nonfinancial sector
screen is a retrospective restriction, not historical SIC. The holdings extract
is selected and cannot establish complete institutional ownership. Report
the available IEX archive comparison separately. Matching observations from
shared or undocumented sources do not certify identity or total returns.
The comparison archive lacks full coverage and verified upstream lineage.
Only provisional diagnostics may be computed with incomplete certification.
The original strict criteria still apply. Zero strict admissions without
independent authentication, corporate actions and exit settlement evidence.
Always NO_ACTION.
