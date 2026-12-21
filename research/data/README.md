# Private data layers · UNVERIFIED

Only new local data preparation was run. No model evaluation, forecast, trading
or regression suite. All counts in coverage/ are provisional. Preserve the
unchanged integrity protocol and use those older results as published.

## What changed

* Candidate archive. The additional 34,824 quarters involve 2,581 SEC
  registrants. A same-class dated 13F and annual filing link with a close
  mark covers 23,695 rows from 1,658 issuers. A CIK plus CUSIP remains a
  provisional key. Full prior data cover 11,659 origins across 1,070 CIKs.
  The private formation view omits future labels. Its underlying quotes
  and some conflict screens are retrospective, so historical availability
  still needs confirmation.
* Matched outcomes. 9,697 complete 21-session pairs cover 1,049 CIKs
  in 63 two-digit SIC groups. The initial close ranges from August 2014
  onward, with the last outcome in March 2020. The database retains all
  1,962 missing outcomes among the prior-complete observations. The known
  Chapter 11 and exit cases contribute zero complete pairs. No terminal
  amount is imputed. Coverage across proxy size bands can overlap.
* Two distinct return definitions. The candidate archive preserves the
  vendor adjustment convention and uses a shared Yahoo lineage. The labels
  table models fractional reinvestment of reported cash at ex-date close,
  before taxes, with no second split adjustment. This assumes no other
  distributions on days without a record. This convention cannot establish
  actual payment, reinvestment feasibility or receipt of delisting proceeds.
* Historical index spells. This is a different population. Of 72,503
  previously disputed days, 4,594 align under the signed cash bridge.
  All 67,909 other disputed days stay isolated, including 8,865 material
  cases. See quality.json for pair and year counts. Per-issue records are
  private. A vendor mismatch does not determine which vendor is wrong.
  Of 6,036 cash months, 21 passed the original comparisons, 1,888 meet
  the revised price screen and 614 also have prior links. Neither screen
  establishes independent provenance. No prior model received these rows.
* Annual drivers. Original acceptance, conservative availability and
  observed amendment cutoffs are distinct from fiscal end. The separate
  45-issuer archive contains 477 issuer-years. See drivers.json for each
  missing or conflicting item. Do not pool these with the 1,049 by ticker.

## Local production

Use the locked research dependencies in requirements-exp004.txt. Keep data
outside the checkout. The production root contains the original db, priceslab,
follow/sealed and follow/check/documents captures. Inputs for the candidate
grid are documented by cohort.attach_sources. The integrity archive alone
does not contain the broad daily feeds or all Companyfacts documents.

    python -m research.data.cohort "$ROOT" "$OUT/cohort"
    python -m research.data.discrepancies "$ROOT/db/verified.duckdb" "$ROOT/follow/sealed/quality" "$OUT/quality"
    python -m research.data.drivers "$ROOT/db/verified.duckdb" "$ROOT/follow/check/documents" "$OUT/drivers"
    python -m research.data.catalog "$OUT" "$OUT/catalog" "$ROOT/priceslab/stock_prices.parquet"

The catalog copies the private Parquet tables to DuckDB and adds formation
and labels. Join on origin inside this release only. Use relative file names
and capture digests to identify a release. Preserve original source versions.
Table and file digests do not prove data lineage.

## Authorization boundary

The [existing access record](../panel/integrity/official_preview.md) remains
in force. No new requests were made to CRSP, WRDS or Sharadar. The next
step requires a new entitlement and a lawful private export. Use the
manifest and five typed Parquet tables in licensed.py. Pin the manifest
externally. Unknown or shared upstream families remain unconfirmed even
after structural ingestion. Cross-provider identity mapping, final settlement
evidence and independent ownership of the underlying feeds require review.
Never substitute the WRDS distribution channel for a separate source.
