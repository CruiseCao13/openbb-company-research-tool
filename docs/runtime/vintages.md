# Filing availability and missing valuation inputs

Use the local hash pins in vintages.py for three historical references.
One additional annual report uses the public EDGAR filing detail. The
[quarterly extract](https://www.kaggle.com/datasets/securities-exchange-commission/financial-statement-extracts)
is version 2, 2017 Q1 only. The [submission extract](https://www.kaggle.com/datasets/vadimvanak/sec-financial-statement-data-sets-extracted)
is version 230, submissions only. Both catalog entries indicate public domain
CC0. These are mirrors of [SEC data](https://www.sec.gov/dera/data/financial-statement-data-sets.html)
and cannot replace a missing primary document. The filing metadata checks
use CIK, accession, form and fiscal end. For the quarterly extract require
the same filing date as well. Never use a later symbol to identify the
issuer. Compare minute buckets and first usable exchange sessions without
changing original times. A nonmatching session requires separate review.

The valuation attribution uses the existing exclusions across all three
releases. Inspect only the exact original annual period, original USD tag,
accession, filing date and registrant. Separate missing pretax values from
economic losses. Test whether continuing income plus tax reproduces the
reported pretax figure in the broader panel before considering any proxy.
Test a second pretax tag separately where the standard field is missing.
It excludes equity-method income and need not measure the same quantity.
Count conflicts, never turn a missing component into zero and make no
substitutions in these releases. Keep all row-level evidence private.

## Quarterly statement checks

Extend the 2017 Q1 parser check to all eight quarters in the same version 2
release from 2015 Q3 through 2017 Q2. Download a single compressed member
per period and retain the local SHA-256 in its receipt. First acquisition
uses public version, declared length and ZIP integrity. Only the 2017 Q1
member has a prior content pin. Process the escaped TSVs incrementally.
Restrict comparisons to annual original single-filer USD facts at fiscal
end over four quarters, with no co-registrant. Keep disagreement and
one-sided coverage separate. Inspect alternate pretax tags for rejected
filings only. One quarterly summary per checkpoint, then a pooled check
in R. Do not change availability times, fill any values or count a second
archive of the same filings as independent verification of market prices.

The seven discrepant original annual statements were read separately.
Compare the signed affiliate income or loss in each financial statement
with the difference between the two pretax constructions. Matching a
reported line explains the difference but does not identify a valid tax
denominator. No formula is changed.

## Selection follow-up

Apply the same two control reasons and 21-session measurement policy used
in selection.py separately to each added cohort. Freeze this comparison
before computing the new controls. Keep all failures. Reconcile gross wealth
paths in R. Compare equal-weight date averages on dates with both groups.
Report the original one-lag HAC interval and leave-one-date-out range.
Also pool the disjoint observations by date before comparing groups.
These are observational composition effects. The four-date cohort is small.
Do not treat the comparison as a test of individual trades.
