# Additional manager cohort

The initial 53 records and controls have been examined. No new holdout is
claimed. Freeze these rules before measuring any returns for added names.
Use the same original valuation, risk, prices and decision policy, 20 formation
dates and next-close 21-session holding period. Keep the previous sample and
the prospective WHR register untouched.

For a bounded first batch, rank additional managers using the size of their
first-quarter 2014 filing only. Use the largest 64 by entry count, breaking
ties by CIK. Require a single original 13F-HR for that quarter filed within
45 days, a holdings report with no other included manager or confidential
omission, matching control totals and USD thousands as reported. Cross-check
manager, accession and filing date with the master index. Exclude the initial
managers. Never require subsequent survival. Process eight managers at a time.
For later positions use the same gates and withhold the quarter after an
amendment becomes public. Work only from the session following filing or
later. An estimated acceptance time cannot support an intraday decision.

Use unflagged positive common share positions under sole discretion, no
options, unambiguous CUSIP and original class. Require the same three dated
marks and 2-cent agreement per mark, the original cover, fiscal and market
screens and the same risk history. Ignore vendor ticker and inferred CIK.
Normalize only explicit common-share labels. Do not mix classes. Omit all
issuer-date pairs from the first candidate set, even its failed valuations.
Count distinct additional issuers and report repeated dates separately.

Reconcile filing values against the historical closing marks. Price or unit
disagreement is a rejection, not a correction. The 13F check cannot certify
the closing auction, dividend convention, split or exit settlement. Verify
the new formation manifests before opening any held-period results. Report
all exclusions and hard-budget misses. No optimization or promotion to a
strict sample. NO_ACTION.

Source: [ZipLime 13F](https://huggingface.co/datasets/ZipLime/institutional-portfolio-13f)
at 507865d4146bd983d90999ab4bfcc9f6c0532a1e, Apache-2.0 metadata, underlying
SEC filings. Private extracts only. Reuse DuckDB and the existing manager,
decision, valuation and accounting functions. The 2014–19 original holdings
and filing tables give broader history than the nine-manager extract. They
share EDGAR provenance. Unit flags may reflect ex-post vendor checks. Filtering
on those flags is a retrospective quality restriction. No new package.
