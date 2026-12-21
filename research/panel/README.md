# Private US historical panel

The decision gate remains **NO_ACTION**. This release supports retrospective
research only. The full methodology is in [the locked protocol](PROTOCOL.md).
The primary issuer implementation and exclusion list were committed at
`db685b3` before viewing the issuer slopes. The calendar HAC in that version
accidentally aligned a Series by integer labels against a period index. It
returned no inference. Passing the original values positionally fixed it
without changing any slope or model. The scenario checks under posthoc_H5
are exploratory. See [sources and licensing](SOURCES.md).

## Reproduce

Use Python 3.12 and the private snapshot outside the checkout. The archived
database is self-contained. The pinned capture SHA is checked before opening
read-only. Different builds can have different physical DuckDB bytes.

```sh
python -m pip install -r requirements-exp004.txt pytest
OPENBLAS_NUM_THREADS=1 python -m research panel --database "$PRIVATE/verified.duckdb" --output "$PRIVATE/new-run"
python -m pytest -q validation/test_{french,risk,fsds,manager,archives,checks,events,panel,case_history}.py
python -m research.panel.export_checks > "$PRIVATE/checks.csv"
Rscript --vanilla validation/panel.R "$PRIVATE/checks.csv"
```

Public CI uses fixtures, event metadata and aggregate slopes. R rechecks the
five slope means, Bartlett calendar HAC intervals and p-values and the six
Holm adjustments. It uses the published H6 bootstrap p-value. No CI request
has access to private daily quotes, manager positions or simulations.
Internally compare numeric fields with tolerance for BLAS variation.

## Data and exclusions

* [SEC annual filings](SEC_README.md) include 69,378 originals and amendments
  across 48 filing quarters, 2010–21. [Financial coverage](evidence/coverage.csv)
  is for US business addresses, independently of index membership. SEC files
  from 2022–24 are sealed separately. Earlier research saw those years.
* [Historical membership](https://github.com/fja05680/sp500) uses dated
  ticker spells, removal dates exclusive. Some dates are reconstructed.
  The 800 spell IDs are unique within this snapshot. They are neither a
  permanent identifier nor a listing history. The daily calendar retains
  1,509,926 expected observations including missing marks. No forward fill.
  The primary issuer screen excludes AAPL, MSFT and NVDA. Broad market and
  industry composites can contain them.
* Screen US-incorporated original annual filers using spell, CIK, SEC
  document name, Vanguard 13F issuer name and implied close within two
  cents. The 24 original quarters span 2014–19. Five amendments censor
  previously usable disclosures. Holdings changes use reported share units,
  so corporate actions and reporting scope may confound H2. They do not
  measure cash flows. Only this manager was tested. Lack of a match
  eliminates most candidates. The [transition review](transitions.csv)
  excludes 74 additional observations and censors windows across changes.
  These exclusions are retrospective. Never use future event dates, expiry
  dates or realized labels as model inputs.
* [Provider reconciliation](evidence/audit.json) compares 2013–17 archives.
  The Cam Nugent archive includes an IEX retrieval script. The Jacksoncrow
  and defeatbeta archives both reflect Yahoo. Marjanovic upstream is
  unresolved. The Plotly copy supplies no new independent evidence.
  No attribution establishes source-level independence. The research
  return chains split-normalized prices and cash dividends and assumes the
  event series is complete. Do not apply a second split adjustment.
* Of 298 historical removals, 128 were coded acquired, one bankruptcy and
  53 renames. The selected spells later include seven acquisition removals.
  [Targeted adverse cases](evidence/case_history.json) have separate issue
  IDs and later filing timestamps. No final settlement was verified.
  Outcomes missing at exits or data gaps remain unresolved. Complete-case
  analysis is vulnerable to selection and survivorship bias.
* The linked panel starts in May 2014. It has 320 issuers, 49 two-digit
  SIC groups, 64 issuers reporting a loss, 23 reporting negative equity
  and none below $1 billion in assets. Just 291 have a one-month label.
  Industry counts vary by test. No small-cap or full-market inference.

## Evidence

[Results](evidence/summary.json) report usable months, firms, full-range
rank coefficients, calendar HAC, missingness, annual expanding forecasts
and exclusion sensitivities. Forecast gain equals one minus augmented MSE
divided by controls-only MSE. Different filters for prediction and sector
demeaning explain differing row counts. Annual windows overlap. Coefficients
refer to rank differences and are not realized portfolio returns.

| Test | Usable issuer count | Result |
| --- | ---: | --- |
| H1, activity on declines | 280 | Negative slope, interval spans zero. No sentiment attribution. |
| H2, manager positions | 273 | Positive slope, Holm p 0.112. No MSE gain. |
| H3, cash generation and safety | 74 | Uncertain negative annual slope on sparse observations. |
| H4, book to market | 133 | Negative slope, interval spans zero. MSE worsened 3.46%. Intrinsic value untested. |
| H5, price movement per dollar volume | 280 | Greater subsequent downside. Full-rank slope 0.748 percentage points, 95% CI 0.320 to 1.176, Holm p 0.00372. Real costs unobserved. |
| H6, 49 industry portfolios | — | Same predicted volatility, monthly CE difference +2.49 bp, interval −3.90 to +9.56. Same gross exposure −2.75 bp. |

H5 reduced pooled forecast MSE 0.52%, helping four of seven years.
The separate equal-month error reduction interval includes zero. Requiring
80 prior comparison days, an in-period next month and no observed flags
leaves only eight estimable months. That subset is too short for inference.
The 49 SIC groups in the stock screen differ from the [49 industry
portfolios](evidence/risk.json) in H6. The latter share a CRSP upstream.

The diagnostic log compares first and second choices, half stock plus
cash, a market proxy and cash. It records a fixed 20 bp round trip on
risky capital and training residual quantiles. These quantiles lack
out-of-sample calibration. Across 57 matched months the first choice
averaged 0.61 percentage points less than the market per month. The
comparison does not match individual stock risk. Ex post best-minus-cash
is a hindsight cost diagnostic. No order, allocation or probability of
profit is produced.

## Rebuilding the private source archive

The portable release carries structured observations and acquisition receipts
rather than multi-GB original feeds. The receipts table contains request logs,
source URLs, dates and hashes. [Pins](pins.json) bind each release input.
External archives can be revised or removed. Retain original downloads
privately under their access terms. An upstream change requires a new version.

With retained captures, the builder expects SEC extracts in seclab/full,
the two membership files spans and spdelta in db/raw, issuer event receipts
and bodies in eventlab, Vanguard originals in managerlab, price archives
in priceslab and the French files in frenchlab. The archive loader validates
Kaggle bytes. The daily auditor checks parsed input hashes at assembly.
The adverse-case supplement is a separate availability audit of the source
archives and is not needed to reproduce the primary tests.

```sh
python -m research.panel.archives "$P" "$P/parsed"
python -m research.panel.checks "$P" "$P/parsed" "$BASE/db/raw/spans" "$P/audit2"
python -m research.panel.manager "$BASE/managerlab" --offline
python -m research.panel.french "$BASE/frenchlab/raw" "$BASE/frenchlab/tidy"
python -m research.panel.build "$BASE" "$PRIVATE/rebuilt.duckdb"
python -m research.panel.case_history "$PRIVATE/rebuilt.duckdb" "$P/parsed" "$PRIVATE/cases"
```

Use a separate staging directory and set P to its priceslab folder.
A regenerated intermediate with different bytes should be investigated
before accepting new hashes. No credentials are stored in this project.
