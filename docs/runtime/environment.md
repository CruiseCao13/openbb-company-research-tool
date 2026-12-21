# Local bootstrap, 2026-12-21

This is the initial environment record. The second release now uses a
separate worktree at cda18ec, a private R 4.6.2 framework and the queue
in scripts/research_runtime/README.md. The original bundle is still missing.
See findings.md, selection.md and disclosures.md for the separate replication.

The initial local checkout was at 83e2a42. The research branch had moved ahead. Use a separate linked worktree based
on PR #8 head ff54d578c9b40be32d63fe2c7448ad110e9ac1a0. Main was d9276ff.
No existing working files, other branches or historical results were replaced.
No open issues were returned by the connected repository issue search.

Observed hardware: arm64, 8 logical CPUs, 8 GiB RAM, approximately 78 GiB
available disk. Git 2.39.5; default Python 3.15.3; reused installed Python 3.13.2
interpreter to create an isolated environment. Rust 1.95.0 available. R/Rscript
and DuckDB CLI were absent from PATH. DuckDB Python and PyArrow are installed
in the new environment. Python dependencies reuse requirements-review.txt and
its existing pinned includes; no new production package was added. Full resolved
versions and package license metadata are retained in the private local bootstrap
outputs. Existing large OpenBB environment was not modified.

GitHub connector confirms push/admin permissions. Local SSH authentication failed
(publickey), and HTTPS push dry-run failed (invalid username/token). No credential
was printed, read from .env, or modified. Use the connected GitHub Git-object API
on this isolated topic branch, with a lease, rather than pushing another branch.
PR #8 was open/draft. Its latest four CI workflows passed at bootstrap; these
are engineering evidence, not independent certification of the private archive.

## Data discovery and exact chain prerequisites

No matching private research package was found in the scoped local project and
prior workspace searches. A broader home search was stopped when it stalled;
this is not a claim that no copy exists anywhere on this Mac or in cloud storage.
Legacy SPY/VOO reports and OpenBBQuant CSVs are separate, selected datasets and
cannot replace the documented 1,049-issuer release. The published counts are
inherited evidence; they were not reproduced locally.

Required files, relative to externally supplied roots:

- DATA/cohort/quarters.parquet
- DATA/drivers/drivers.parquet
- DATA/quality/daily.parquet (historical spell reviews)
- SNAPSHOT/verified.duckdb
- SNAPSHOT/v1/issuer_months.parquet
- SNAPSHOT/sec/facts.parquet
- BUNDLE/case.json (genuine dated scenario and portfolio assumptions)

A genuine monthly study additionally needs BUNDLE/panel.parquet and
BUNDLE/matched.parquet. Without those, inference remains blocked. The first
valuation stage creates estimates.parquet for the second stage. Rebuilding the
full release needs the other original sources listed in research/data/README.md,
including ROOT/db/verified.duckdb, ROOT/priceslab/stock_prices.parquet,
ROOT/follow/sealed/broad.parquet and the original Companyfacts captures. Existing
source hash contracts remain mandatory; file existence is not certification.

## Claim and evidence

Hypothesis: missing originals and unchanged failed inputs must never become a
successful investment experiment, nor trigger unlimited replay. The new runner
uses existing production valuation/review entry points, a shared worktree lock,
streaming input hashes, fresh private destinations, remote-base checks, disk and
thread controls, stage timeouts, atomic state and an append-only journal.

Directed command: `python -m pytest -q validation/test_runtime.py validation/test_decision.py tests/test_research_entrypoint.py`.
Initial result: 12 passed. Engineering fixtures are synthetic and explicitly
not market evidence. Additional final validation is recorded in the PR and local
bootstrap report. No old frozen market experiment was rerun without new data.

Status: runtime IMPLEMENTED with directed engineering verification. Real-data
chain BLOCKED. Scientific validity NOT_VALIDATED. Local R checks BLOCKED. No
investment edge, forecasting improvement, fills or prospective safety established.
Always NO_ACTION; no purchases, broker connections, trades or merges.
