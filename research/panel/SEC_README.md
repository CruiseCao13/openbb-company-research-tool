# SEC annual filing panel

The [SEC Financial Statement Data Sets](https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets) are reprocessed extracts from primary financial statements. SEC states that December 2024 reprocessing changed the scope of included facts. Earlier-year XBRL coverage is sparse. These observations preserve accession and acceptance time, but do not recreate all contemporaneous historical feed vintages.

Set SEC_USER_AGENT to an identifying contact before online requests. For each requested filing quarter (not fiscal quarter), download to a new private directory. Pass the complete explicit list of quarter codes from the frozen manifest to both commands. Example for one quarter:

    python -m research.panel.acquire_sec "$RAW" 2015q1
    python -m research.panel.fsds "$RAW" "$OUT" 2015q1
    python -m pytest -q validation/test_fsds.py

Python 3.12, pandas and pyarrow suffice for the extraction. The downloader writes JSON receipts with URL, HTTP metadata, version, UTC wall times and SHA-256. The reader rechecks SHA-256 and ZIP CRC during extraction. Compare observed hashes with the original frozen manifest before treating a new download as a replay. No automatic blessing of upstream revisions. The study keeps 2022–2024 in a separate directory and prohibits ingestion from those quarters.

The annual panel preserves original 10-K and amended 10-K/A observations keyed by accession. Preserve CIK as text. SEC acceptance is the reported wall time, without guessing a UTC offset. The earliest eligibility is strictly after both filing and acceptance dates. Invalid or future period ends are ineligible. Query via asof(panel, decision_day) with an ISO day to obtain the latest known filing per issuer and period. A partial amendment can make earlier fields unavailable, by design. Exclude ambiguous records, multiple registrants, nonstandard fiscal periods and missing inputs in analytical screens. No interpolation of absent or competing values.

Annual flows require exactly four reported quarters. Stocks require instant facts. Both use exact period end, undimensioned US-GAAP facts, no co-registrant and USD, except shares. The free cash flow proxy is operating cash flow less nonnegative cash PP&E purchases, without filling absent capex from other tags. The measure is not FCFF. Reported CommonStockSharesOutstanding is an undimensioned instant share count, not diluted shares. Reconcile share classes, intervening corporate actions and quotation units before multiplying by price.

SEC business address, incorporation country and SIC describe the filing. None establishes US listing or active trading. CIK identifies the registrant. Neither CIK nor the instance filename token identifies a tradable share class or proves ticker continuity, acquisition or delisting. Do not infer delistings by observing a last filing. A separate historical security master and event layer are required.
