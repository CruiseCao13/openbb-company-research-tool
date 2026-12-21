# Research math boundary (incremental migration)

Decision: Python owns production financial mathematics. Rust owns orchestration
and engineering validation; R will be an independent reference implementation,
not a production dependency. Existing public commands remain compatible.

First migration: `scripts/research_math.py` contains the already tested rolling
return and Sortino implementations, plus one canonical drawdown path. The
legacy Python report and the chart subprocess invoked by Rust use this module
for drawdown. The legacy public imports remain intact. Other risk and return
functions are not yet migrated.

## Drawdown contract

For chronologically ordered positive finite observations, drawdown at observation
t is price(t) / max(price(0..t)) - 1. The minimum of the series is maximum
drawdown (signed fraction, not a percentage). Chart values are multiplied by 100
for display only. The display crop does not reset the running peak. Invalid
prices and duplicate or reversed dates are rejected; rendering reports data
gaps rather than passing an invalid series.

The chart manifest records calculation and display scope, formula version,
signed maximum and final drawdown, the supplied price basis, and the absence of
a verified trading calendar and benchmark. A chart PASS concerns rendering,
not source accuracy or completeness. Close-price drawdown is not necessarily
total-return drawdown, especially around splits/dividends. Historical provider
truncation and independent exchange-calendar verification remain open.

## Follow-up gates

- Version and validate a cross-language data contract, including nullability,
  provider provenance, price adjustment and point-in-time disclosures.
- Move remaining risk/return calculations and have Rust consume canonical
  structured metrics rather than reimplementing them. Add Rust-to-Python
  end-to-end offline fixtures.
- Independently validate critical models in R with fixed fixtures and
  tolerances; benchmark performance before introducing native acceleration.
- Audit AI result provenance and separate batch model inputs from evaluation
  labels. Do not delete existing modules until callers and regression tests
  demonstrate compatibility.

The first migration does not establish investment predictive validity, verified
market data, or an R validation result.
