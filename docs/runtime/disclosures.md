# Filing index reconciliation

Obtain the 16 Parquet objects named in scripts/research_runtime/filing-index.json
under the private data/raw/kl3m-index-edgar-filings directory. Original data
from SEC EDGAR, indexed by the [ALEA Institute](https://huggingface.co/datasets/alea-institute/kl3m-index-edgar-filings)
at cc9d0fe0a293b7cdef39bd410c559f7448fdbebe under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Filtered and normalized locally. Retain accession, padded CIK, raw acceptance
text, filing dates, periods and item lists. Discard contact details. These
mirrors have common underlying filings. A match supplies no independent quote
confirmation or assurance that vintage data were available at the time.

The detail index had zero exact original 10-K matches for 30,609 driver
observations. Separate 10-K and 8-K extracts on the same host reproduced the
overlap problem. The first aggregation failed on an undefined count. An
explicit filtered count now preserves the missing denominator. The master
index is checked separately using the 20 shards in master.json under
data/raw/SEC_filings_1994_2024 from the [public EDGAR master mirror](https://huggingface.co/datasets/kapilrao/SEC_filings_1994_2024).
Keep those files local. They supply neither acceptance times nor item tags.
Compare master dates, flag any post-original amendment for review and report
unresolved timestamp coverage explicitly. Never substitute midnight.

The reconciliation checks fiscal periods, filing dates, the date component of
acceptance against the first allowed session, observed 10-K amendments and
a prior original manager accession. It cannot verify clock offsets within a
day, complete restatement history or all three manager filings. Count amendment
coverage over all fiscal years for CIKs represented in the driver set.
The additional index is only an audit of the prior release. Discrepancies
require an independent source review before any new study can rely on them.

[Form 25-NSE](https://www.sec.gov/rules-regulations/exchange-delistings) can
appear under both exchange and issuer. Count distinct accessions and preserve
CIK associations. Inspect notifications for candidate CIKs in 2014–20 and for
sealed CIKs from one year before formation through the outcome. Even a correct
issuer match can concern a different security. No payment, last trade, relisting
or delisting loss can be inferred from a filing. No synthetic zero returns.

On the worst contribution day per within-budget hold miss, look for a
[Form 8-K](https://www.sec.gov/forms/form8-k.pdf) filing within one calendar
day, distinguishing results disclosures under Item 2.02 and listing notices
under 3.01. Use filing dates only for post-score diagnostics. Filing dates
are not the time of a public announcement. The tests cannot identify causation.
No changes to any frozen forecasts, decisions or holding-period returns.

## Observations

All 30,609 driver records matched a unique master accession and filing date.
The 4,785 distinct amendment and CIK pairs in the driver population were also
in the first mirror. Neither result verifies the completeness of as-released
data. All 53 original acceptance timestamps remain unresolved by this check.
The most recent manager accession preceded formation for each sealed record.

Two earlier Form 25-NSE filings matched two CIKs across four formation windows.
Neither notice was filed during the holding period. The affected class and
settlement remain unknown. In the wider candidate set 33 filings matched 28
issuers over 2014–20. See filing-coverage.json for filing and role counts.

Five of the nine worst loss days had a nearby 8-K in the master index, covering
six accessions. Only two had matching detail records. Both identified Item 2.02.
The four missing lists cannot be classified as non-events. One of these two
identified windows had an opening gap alone beyond the contribution threshold.
Retain every case for review. No independent certification was established.
