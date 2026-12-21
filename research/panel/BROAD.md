# Non-index issuer candidates | descriptive extension only

Run from the repository root with the private database and the existing
Yahoo capture. Keep the output directory and security-level files private.

    python -m research.panel.broad db/verified.duckdb priceslab/parsed/yahoo.parquet broadlab
    python -m pytest -q validation/test_broad.py

Use broad.parquet for candidate inspection and broad.json for aggregate
coverage. This extension tests coverage only. No new predictions or
orders. It never changes the original H1–H6 populations.

* Anchor on one manager's first 13F for each quarter in 2014–19. Use the
  first exchange session strictly after the SEC acceptance date in New York.
  Discard a document if the original has already reached an amendment date
  by that session. Two of 24 quarters yield no usable records. Q4 2019
  first became usable in February 2020.
* Keep ordinary common positions with unique normalized name and CUSIP.
  Link to a single US-incorporated SEC filer by normalized name. Require a
  single-CIK, unambiguous FY 10-K public before the quarter's last session,
  at most 550 days old at disclosure. Reject prior ticker collisions and
  relevant known amendments. The XBRL filename prefix is only a ticker
  hint. Exclude the three legacy names and reconstructed S&P 500 overlaps
  by ticker on either date and by prior dated issuer links over the span.
  CIK plus CUSIP is a provisional pair. It does not establish listing,
  delisting, continuous identity, corporate actions or tradeability.
* Starting with 96,650 aggregated manager records leaves 90,190 active
  reports' positions, 73,628 unambiguous common positions, 40,492 issuer
  matches after the legacy exclusion and 34,824 non-index candidates
  across 2,581 CIKs in 66 two-digit SIC groups. Distinct issuers can appear
  in several size groups and in the index at other dates. Do not add these
  counts to the main study or to each other.
* Approximate quarter-end equity size with 13F value divided by reported
  shares times lagged issuer common shares. Preserve unavailable values.
  This can be distorted by reporting lags, class differences, restatements,
  splits and rounding. Post hoc unit checks quarantine missing shares,
  a manager position larger than the issuer share count, reported marks
  below $10,000 in aggregate, share counts outside 100,000–10 billion,
  missing or nonpositive assets and capital/assets outside 0.01–100.
  These diagnostic cutoffs are assumptions, not a proven correction.
  Size bins use nominal US dollars with boundaries $300m, $2bn, $10bn.
  The two simple ratios use the same lagged denominator. No valuation
  accuracy claim is possible without stronger identity and unit evidence.
* The archived Yahoo quote is a separate left-joined comparison. No
  missing quote or discrepancy filters a candidate or determines its size.
  The 23,752 within two cents, 2,738 outside and 8,334 missing marks
  do not establish independent daily coverage. Retrospective splits
  and rounded 13F values can explain part of the discrepancy.
  The manager's holdings, share-class filter, disclosure support and
  successful link requirement all induce selection. Missing terminal
  outcomes and failed issuers are not resolved by this extension.
