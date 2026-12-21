# Reuse review — observed-history validation

## Selected: Pydantic v2 (existing dependency)

- Upstream: https://github.com/pydantic/pydantic (MIT).
- Existing dependency in requirements.txt and Python CI; now declare >=2,<3 for both provider installation paths. Locally tested version: 2.13.4. This range is not a research environment lock.
- Use strict typed fields and constraints plus an explicit OHLC relationship validator. Do not implement a private validation framework. Retain existing JSON Schema for the Python/Rust wire contract; actual calendar date parsing does not rely on optional JSON Schema format checks.
- Provider normalization accepts numeric strings when supplied by vendors, but never converts booleans into prices. Missing optional values remain null; a missing/invalid close rejects the observed series. Rust independently checks the same boundary invariants when loading serialized cache.
- Contract v2 rejects old v1 caches; refresh with --force. Two valid observations are a structural minimum, not sufficient for long-horizon research. Less than 1000 observed rows triggers a short-history warning and a second A-share source attempt (heuristic, not expected session count). No series is spliced across provider/adjustment bases.
- Integration evidence: offline synthetic provider fixtures and Rust cache tests. Market accuracy, license to redistribute provider responses, and real availability remain unverified.

## Other evaluated components (not adopted in this increment)

- JSON Schema: retain independent wire-document schema; format checking alone is optional in many implementations and cross-row/cross-field conditions require explicit logic.
- Pandera (https://github.com/unionai-oss/pandera): evaluate for bulk DataFrame validation once Parquet datasets exist. Not installed here; avoid a second overlapping dependency before profiling.
- Exchange Calendars (https://github.com/gerrymanoim/exchange_calendars): Apache-2.0, Python >=3.10 on upstream master. Candidate for exchange sessions; not installed in this environment. Next step: pin compatible release, test exchange mapping, actual holidays and coverage. No custom calendar implementation.
- OpenBB: existing v4-style adapter is a placeholder, and upstream V5 provider namespaces differ from V4 shared routers (https://docs.openbb.co/odp/python/faqs/data_providers). Explicit provider selection and versioned compatibility tests are prerequisites; OpenBB is not itself an independent market data source when it wraps the same upstream. The package is not installed locally. No new production adapter or claims of real cross-source verification in this increment.
- Storage: evaluate DuckDB/Parquet for immutable research snapshots, no custom file engine. Raw vendor responses and redistribution permission remain separate open requirements.

## Original project contribution

Data-specific provenance and fail-closed cross-language cache contracts; selecting an intact valid source without mixing adjustment bases; future point-in-time evidence and hypothesis workflow. Validation libraries do not certify market observations or financial correctness.
