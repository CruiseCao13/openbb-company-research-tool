# Provider provenance contract (P0)

The v5 bridge records adapter-level evidence, not independent verification of
upstream financial facts. The top-level provider identifies the selected adapter
for compatibility. The structured metadata.provenance describes the returned datasets.

- requested_provider: CLI selection including auto.
- selected_adapter: adapter that produced the payload.
- actual_providers: suppliers of returned datasets, not installed packages.
- dataset_sources: supplier, callable/interface, package version where available.
- attempts: recorded routing outcomes; NOT_IMPLEMENTED is not success.
- fallback_used and fallback_reason: fallback selected or attempted; a failed
  fallback has no claimed successful dataset.
- retrieved_at: UTC payload assembly time, not disclosure time.

A-share payloads can combine Sina prices and Eastmoney financials. OpenBB,
Tushare and Baostock are placeholders for the relevant v5 routes; package
installation is not evidence of retrieval. Old cached successes without
provenance require --force to refresh. Cached errors remain errors.

The 260-observation truncation, price adjustment, calendar verification,
point-in-time fundamentals and live-source reconciliation remain open. A PASS
here is not research-grade data certification.

Review the stacked branches in dependency order: PR #2 (math and CI), then
the provider provenance PR, then the cleanup-to-main candidate with both
required CI checks. No direct main push or protection bypass.
