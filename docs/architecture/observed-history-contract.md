# Observed market history contract — P0 increment

All rows returned by yfinance, AKShare's price helper and Eastmoney are
retained; Sina requests up to 1500 and retains all returned rows. These are
requests, not promises of delivery, exchange trading-session completeness or
adjustment correctness. The existing Sina-first routing is unchanged.
The optional AKShare price helper is tested but remains unused by default.

The payload records requested scope, actual row count, first/last date,
provider-supplied price basis, and explicitly false calendar/adjustment
verification flags. OHLC, adjusted close, dividends and split values are
preserved when supplied; absent values are null. Vendor action values are
not independently validated nor converted into a total-return series.

Dates must be canonical, strictly increasing and unique; close must be
finite and positive. Invalid observations remain in raw and normalized
history, but the provider gate rejects the series. Existing caches lacking
the scope or with inconsistent row counts cannot be marked PASS; use
--force to fetch again. PASS means the observed rows meet this structural
contract and provenance rules, not that the requested interval is complete.

JSON Schema now describes nested price and statement rows and accepts a null
error on Rust serialization. Rust holds the added fields and preserves
missing observations on normalization. This does not implement independently
verified exchange calendars, cross-vendor reconciliation, adjustment
validation, or point-in-time fundamentals. No investment inference is
permitted from synthetic fixtures.
