# Filing clock audit

This is a targeted retrospective audit. The original issuer screen supplied
CIKs. We took all 15 original/revision pairs with the same CIK and FSDS
period, an original filed from 2018 onward and both filings before 2022.
Conditioning on a subsequent amendment precludes using this cohort as a
historical investment universe or estimating the market-wide revision rate.

For each EDGAR accession we retrieved the SEC complete-submission text. The
private ZIP contains each original header, HTML primary filing and associated
XBRL instance as SGML sections, plus UTC retrieval times, URL, version and
SHA-256 for the full response and reduced extract. The full responses remain
private. Validate against the manifest digest pinned in filing_clock.py.
Use the historical database and the ZIP as separate read-only inputs.

    python -m research.panel.filing_clock "$PRIVATE/verified.duckdb" "$PRIVATE/filings.zip" "$PRIVATE/new-clock"
    python -m pytest -q validation/test_filing_clock.py

To rebuild an extract, pass a new ZIP path and append the directory of original
responses and receipts.jsonl as the last argument. Replaying the same capture
requires the original receipts. A fresh retrieval represents a new vintage.

The clock uses SEC header wall time to seconds. The first allowed session is
strictly after both the filing day and acceptance day. The first allowed
amendment session closes the original's interval. Revision values are never
backfilled. Ambiguous chains fail closed. The session rule is a conservative
daily convention. It cannot establish the exact time of public dissemination.

All 30 FSDS timestamps differed by 1–30 seconds, including four filings
accepted before their formal filing date. No first eligible session changed.
For Tyson, Dollar Tree and Kroger, both original and revision period ends
were three days later in the SEC header. The existing monthly screen
retained 22 of 206 candidate issuer-months for these accessions, all inside
the raw windows. Of 178 months beyond expiry, 146 were flagged amended and
32 were excluded earlier as stale.

We check four US-GAAP tags using the embedded XBRL instance, including
SEC-derived instance XML for inline filings. Criteria are exact header date,
undimensioned USD facts for the same registrant, and 364–371 days inclusive
for flows. Of 120 tag checks, 96 were equal, 22 unavailable under both
definitions and two present only in the instance. Colgate's USD 553 million
PP&E acquisition tag was absent from both corresponding annual extracts.
The reason is unproven. Three pairs changed at least one comparable tag.
This does not validate every financial disclosure or each rendered HTML cell.

The [SEC reprocessing notice](https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets)
describes a December 2024 change to select submissions and numeric data using
SEC-rendered primary statements. The extract may omit older filings or facts.
Its timestamps and normalized period ends cannot recreate every original
filing or feed vintage. The audit cannot detect amendments absent from the
sampled FSDS universe. It does not alter the frozen historical model.
