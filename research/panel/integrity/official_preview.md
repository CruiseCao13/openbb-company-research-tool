# Official no-account preview checks

The 2026-12-21 requests yielded **zero eligible daily records**. No signup, account access, paid order or contact was attempted. Preserve only the public request metadata and aggregate checks in the repository. Demo bytes remain local for this evaluation.

| Source | Observed response | Evidence decision |
| --- | --- | --- |
| [CRSP product page](https://indexes.morningstar.com/research-data-products/crsp-us-stock-databases) and [legacy sample guide](https://www.crsp.org/wp-content/uploads/2023/09/CRSP_Sample_Data_and_Software_Guide.pdf) | Both requests returned HTML. The legacy PDF link redirected to the Morningstar market index homepage. | Neither response contained an export of daily stock records. |
| [WRDS CRSP example](https://wrds-www.wharton.upenn.edu/demo/crsp/result/) and [public output](https://wrds-www.wharton.upenn.edu/demo/crsp/data/) | The summary advertises 48 observations. The response actually contains 24 unique security-months, two PERMNOs and 12 monthly dates in 2006. No changes of ticker within the observed identifiers. All DLSTCD entries are empty. Eight rows have distribution codes. | Excluded. Outside target period. No daily volume, stock-level return, distribution amount, terminal return or PERMCO. The value-weighted index return cannot represent an individual stock. A blank delisting code does not validate delisting treatment. |
| [Nasdaq Data Link Sharadar SEP](https://data.nasdaq.com/databases/SEP/documentation?anchor=sample-data) | Documentation describes a sample window from September through December 2018. The public page returned a JavaScript shell. A direct IBM request within that window returned HTTP 403 with QEPx04. | [Nasdaq error definitions](https://assets.ctfassets.net/mx0rke14e5yt/7HbzPZkXIXV00gwlYIaX2k/83cfd5f6a610e85e4d5a1d3bb3808939/ERROR_CODES_-_API_FOR_TABLES_DATA.pdf) identify permissions or trial limits. The response does not distinguish them. No price or event rows were obtained. |

No independent upstream pair, daily reconciliation or evidence of terminal settlement was established. WRDS distributes CRSP data and cannot corroborate CRSP independently. Keep this diagnostic separate from the security universe, historical labels and all hypothesis tests.

## Reproduce

Use a new private directory outside the repository. No API key is used. Current web resources can change. The error log preserves the digest of denied responses without their payload.

    python official_samples.py "$NEW_PRIVATE_DIR"
    python inspect_demo.py "$NEW_PRIVATE_DIR"

The capture log contains UTC request times, original and resolved URL, response status, size, content type and SHA-256. Compare the resulting diagnostics with sample_audit.json. A change in access status or a new dataset requires separate review for licensing, version, identity, source lineage, field scope and terminal-event semantics.
