# OpenBB Company Research Tool

## AI-Native Financial Mathematics, Analytics and Verification Engine

Check a historical return or risk calculation from the underlying observations. The engine reports the recomputed value, definition, units, assumptions, input digest and comparison for each claim. The caller supplies the data and interprets the result. The core works offline without a model, vendor account, database or Git checkout.

### Monitor a company locally

The optional [monitor and MCP guide](docs/architecture/research-monitor.md) describes SQLite, public feeds, cached filings, FinanceToolkit comparisons and the separate permission for recording judgments. Install with `python -m pip install ".[monitor]"` in a clean Python 3.13 environment. Configure private storage and sources before calling `openbb-research monitor start`. Use `openbb-research analyze RKLB` for a human summary, `openbb-research snapshot RKLB --json` for programmatic access and `openbb-research mcp serve` for a read-only stdio session.

### Run a verification

Use Python 3.10 or later in a clean environment. Install from this revision or a wheel built from it. Only NumPy and pandas are direct runtime dependencies for the base calculation.

```sh
python -m pip install .
cresearch verify < examples/verify-returns.json
cresearch capabilities
cresearch schema
```

`openbb-research` accepts the same commands. With dependencies already installed, `python -m research verify` also works from the checkout. To work completely offline at installation time, supply a wheel directory including dependencies to `pip install --no-index --find-links`.

```python
import json
from pathlib import Path
from openbb_company_research_tool import verify_returns

data = json.loads(Path("examples/verify-returns.json").read_text())
result = verify_returns(data)
for metric, check in result["comparisons"].items():
    print(metric, result["metrics"][metric]["value"], check["status"])
```

In the [synthetic example](examples/verify-returns.json), a split and cash distribution produce a 2% total return. A claim of −5% drawdown disagrees with the −10% recomputation. The submitted Sharpe uses a different definition. The comparison flags that difference before comparing numbers. Remove `claims` to calculate without comparing.

**Data quality and computation have separate outcomes.** A successful calculation on externally supplied prices remains `LIMITED`. A matching claim says nothing about the authenticity of the inputs, the economic assumptions or future performance. Investment decisions remain with the caller. No broker integration or order authorization.

- [Data, formulas and error handling](docs/architecture/return-risk.md) · [Architecture](docs/architecture/research-core.md) · [Source audit](docs/architecture/kernel-audit.md)
- [Development rules](AGENTS.md) · [Queue and roadmap](docs/roadmap/research-and-decision-science.md) · [Independent R reference](validation/return_risk.R)
- Optional extras include `calendars` for daily XNYS, `valuation` for the historical root solver, and `legacy` for earlier report arguments. Python exposes `dcf_path` and `wacc` separately. The JSON verification service currently covers returns and risk. The optional monitor exposes local stdio MCP. Remote MCP and REST are future work.

### Research archive

The older research protocols, evidence and negative results remain available for reproduction. Historical decision rules apply only to their respective studies. For current development use the architecture and roadmap above.

<details>
<summary>Earlier scope, study results and compatibility instructions at cda18ec</summary>

## Evidence-first investing · Quantitative Research & Decision Science Engine

A research system for a deceptively difficult question: **when does available evidence justify committing capital, and when is doing nothing the better decision?**

The project brings together corporate finance, statistical inference, market conditions and portfolio risk. Its purpose is not to generate a convincing AI report, predict a price with false precision, or treat a profitable backtest as proof of sound judgment.

> **Research only — BLOCKED / NO_ACTION.** All outputs are offline and live trading is prohibited. No broker connection or orders. The main branch currently contains the legacy research CLI; the integrated Python research engine and the findings below are a [development preview](https://github.com/CruiseCao13/openbb-company-research-tool/pull/8).

[Research architecture](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/docs/architecture/research-core.md) · [Decision protocol](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/research/DECISION.md) · [Historical results](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/research/experiments/exp004/results.json) · [Broad-panel protocol](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/research/panel/PROTOCOL.md) · [Core development PR](https://github.com/CruiseCao13/openbb-company-research-tool/pull/8)

## 1. Investment thesis

A price is an observation, not a verdict on a business. Market prices may reflect both fundamentals and market participants' expectations, liquidity and positioning. The research starts from five distinct dimensions rather than one composite stock score.

| Dimension | Question | Evidence and method |
| --- | --- | --- |
| **Value** | What must the business deliver to justify its price? | SEC filings, cash generation, financial resilience, forward/reverse DCF, sensitivity |
| **Sentiment** | How do conditions and participation change? | Return, turnover and volatility proxies; hypothesis tests, not direct emotion measurements |
| **Capital** | What is observable about capital allocation? | Timestamped institutional holdings; distinguish holdings, trade direction and actual flows |
| **Liquidity** | Could the position be traded at an acceptable cost? | Volume, turnover, impact proxies; executable spread/depth still missing |
| **Risk** | What happens if the thesis or conditions are wrong? | Joint expected shortfall, stress, portfolio concentration, model uncertainty, personal liquidity |

Macro conditions (rates, inflation, growth, employment and credit) provide context, not automatic buy/sell signals. Conditional reasoning is not evidence of causality; each proposed relationship must be tested against alternatives and confounding factors.

Three design principles govern the system:

- **Evidence precedes conviction.** A model is not permission to ignore contradictory facts.
- **A good decision is not the same as a good outcome.** Evaluate the information available at decision time, not only realized profit.
- **Capital has alternatives.** Compare the proposal with a diversified benchmark, holding the current allocation, and waiting in cash. Avoid leverage; risk and personal liquidity are hard constraints, not score bonuses.

## 2. System topology

This is a **target architecture**, not a claim that every box is production-ready. Solid paths show the intended information flow; the feedback path repeats research without rewriting historical evidence.

```mermaid
flowchart TB
    subgraph INPUT["01 · Observations and conditions"]
      direction LR
      A["Market data<br/>Price · volume · actions"]
      B["Corporate disclosures<br/>SEC filings · holdings"]
      C["Macro conditions<br/>Rates · growth · credit"]
    end
    A --> Q
    B --> Q
    C --> Q
    Q["02 · Evidence layer<br/>Identity · timestamps · independent checks · missingness"]
    Q --> V["Business and value<br/>Cash flow · reverse DCF"]
    Q --> S["Statistical inference<br/>Hypothesis · uncertainty"]
    Q --> L["Capital and liquidity<br/>Holdings · turnover · impact"]
    V --> P
    S --> P
    L --> P
    P["03 · Candidate comparison<br/>Invest · hold · benchmark · cash"]
    P --> R["04 · Independent risk gate<br/>Loss budget · liquidity · concentration · personal constraints"]
    R --> T["05 · Out-of-time validation<br/>Costs · matched benchmarks · stress · evidence quality"]
    T --> D{"06 · Deployment eligibility"}
    D -->|"Evidence missing or limits fail"| N["NO_ACTION<br/>Record blocker and review trigger"]
    D -->|"All research gates pass"| E["Eligible for paper review<br/>Not automatic execution"]
    T -.->|"Contradictory evidence"| Q
```

## 3. How a decision is derived

The following decision tree is the intended **research eligibility policy**. The present engine implements a conservative negative gate; it does not yet generate eligible live or paper orders.

```mermaid
flowchart TD
    A["Define the decision at time t<br/>Capital · horizon · alternatives"] --> B{"Identity, as-of data and<br/>independent evidence sufficient?"}
    B -->|No| X["NO_ACTION<br/>Record reason; obtain evidence"]
    B -->|Yes| C{"Business and valuation thesis<br/>consistent with observable conditions?"}
    C -->|No| X
    C -->|Yes| D{"Incremental expected utility<br/>over benchmark / cash / hold?"}
    D -->|"Unknown or nonpositive"| X
    D -->|"Evidence supports"| E{"Risk, liquidity and personal<br/>loss capacity within limits?"}
    E -->|No| X
    E -->|Yes| F{"Unseen-data validation and<br/>execution assumptions passed?"}
    F -->|No| X
    F -->|Yes| G["Paper-review candidate only"]
    X --> H["Decision record<br/>Evidence · assumptions · falsifiers · review date"]
    G --> H
    H --> I["Evaluate process separately from outcome"]
    I -.->|"New evidence or invalidated thesis"| A
```

The policy is deliberately asymmetric: it is easy to reject an opportunity, hard to establish a justified advantage. A statistical model may estimate an advantage but cannot override a failed evidence or risk condition. A Kelly allocation is meaningful only conditional on credible probability and payoff estimates; synthetic stress tests are not a real-security sizing model.

### From principles to measurable tests

| Principle | Falsifiable research task |
| --- | --- |
| Conditions matter | Ask whether trading activity adds information conditional on a preceding decline, after controls. |
| Cash generation matters | Test whether cash profitability and balance-sheet resilience predict subsequent relative outcomes. |
| Price is not value | Reverse the cash-flow model to expose implied growth, then test value signals against a historical benchmark. |
| Liquidity has a cost | Test downside and impact proxies; require spread/depth and execution evidence before claiming tradeability. |
| Risk comes first | Hold risk limits fixed and compare actual exposure, tail estimates, passive breaches, costs and net results. |
| Outcomes are noisy | Use time-ordered tests, uncertainty, negative results and independent references. No parameter selection on the inspected holdout. |

## 4. What distinguishes this research

Market data platforms provide observations; valuation libraries provide calculations; backtest engines replay rules. This project intentionally **reuses** those capabilities. Its intended contribution is the layer connecting them: a transparent, falsifiable decision process with explicit alternatives, evidence provenance, independent risk vetoes and review triggers.

- **Auditable reasoning rather than opaque scores.** An observation, assumption, inference and risk constraint are separate records. Missing information is not replaced by an AI-generated value.
- **Comparable experiments rather than headline returns.** Matched exposure and matched estimated risk address different research questions. Both active and baseline portfolios are measured with the same fee assumptions.
- **Negative findings are useful evidence.** Failed strategies, rejected hypotheses, adverse parameter sensitivities and risk-limit breaches remain in the research record.
- **Reuse first, independent verification where it matters.** Python is the scientific core; R checks selected numerical results independently; Rust provides engineering compatibility and CLI support. NumPy, pandas, SciPy, statsmodels, DuckDB, Parquet, Exchange Calendars and optional Backtesting.py are reused rather than reimplemented.

These are project design distinctions, not a claim of a novel financial theorem, unique industry capability or established alpha.

## 5. Evidence so far · development branch

Historical research and numerical checks have run, but the three original issuers are selected survivors, daily quotation reconciliation remains incomplete, and genuine prospective validation has not passed.

**Matched strategy results (2023–2024; three issuers, virtual capital USD 100,000, 0.1% one-way friction):**

| Comparison | Active | Control |
| --- | ---: | ---: |
| Matched gross investment | +49.48% | +41.15% |
| Matched estimated joint ES | +48.07% | +41.66% |
| Independently capped portfolios | +50.93% | +55.86% |

All three nominal HAC confidence intervals for the mean daily spread include zero. No stable advantage is established.

**Risk reservation diagnostic (same 502 historical sessions):**

| Target reserve | Active close-update breach days | Active net return | Capped basket net return |
| ---: | ---: | ---: | ---: |
| 0% | 248 | 50.93% | 55.86% |
| 10% | 0 | 44.99% | 49.24% |
| 20% | 0 | 39.25% | 42.87% |
| 30% | 0 | 33.70% | 36.74% |

The hard limits were held fixed. Zero observed close-update breaches is **not** continuous risk control, nor proof of future safety. No reserve was selected; the active arm trails the capped basket in all four retrospective scenarios.

**Implementation and acceptance**

| Layer | Current development state |
| --- | --- |
| Data & time alignment | Historical captures and filing timestamps; independent daily price and complete PIT verification pending |
| Mathematics | Shared calculations, regression tests and separate Python/R valuation checks |
| Valuation & statistics | DCF, cash-proxy reverse DCF, historical factor/activity research; model assumptions and generalization remain uncertain |
| Portfolio risk | Unified historical cash ledger, costs, ES, stress and reserve diagnostics; actual execution not validated |
| Decision evidence | Integrated offline `assess` entry, explicit flags and NO_ACTION; no positive execution authorization |
| Broad sample | Frozen historical-panel protocol, identity screening and future validation priority; no claim of successful large-sample inference |
| Live or paper execution | Not enabled |

See the [decision evidence](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/research/DECISION.md), [EXP-004 methods](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/research/experiments/exp004/METHODS.md) and [broad-panel eligibility protocol](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/research/panel/PROTOCOL.md). Original private vendor rows are not distributed here.

## 6. Repository and reproducibility

The main branch retains the original research tool. Run its legacy help and Rust CLI from the repository root:

```bash
python scripts/company_research_tool.py --help
cargo build --manifest-path research-rs/Cargo.toml --bin research-rs
research-rs/target/debug/research-rs --help
```

On the [integration development branch](https://github.com/CruiseCao13/openbb-company-research-tool/tree/integration/research-core), use the unified offline entry:

```bash
python -m research status
python -m research assess --snapshot "$SNAPSHOT" --external "$EXTERNAL" --output "$OUT"
```

The assessment requires authorized private snapshots, an independent output directory and the documented environment. It is not a live market signal. See the pinned [development README](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/README.md) for full setup and exact replay instructions.

```text
research/core/          Shared financial mathematics and decision evidence
research/experiments/   Frozen historical experiments and protocols
research/panel/         Broad-sample research and eligibility protocol
providers/              Data adapters and provenance contracts
validation/             Independent numerical and statistical checks
research-rs/            Rust engineering and legacy CLI
tests/                  Regression tests
```

The [US historical panel](research/panel/README.md) covers 320 linked issuers. Two Yahoo archives are not independent price confirmation. The SEC extract is not a full vintage point-in-time database. The [replay results](research/panel/evidence/summary.json) document exclusions and unresolved terminal returns.

[Legacy CLI](README.v5.md) · [Roadmap](docs/roadmap/research-and-decision-science.md) · [First US dataset](research/experiments/README.first-us-dataset.md) · [Disclosure timeline](docs/assets/research-architecture.png) · [Drawdowns](docs/assets/experiment-001.png) · [Dividend timing](docs/assets/risk-preflight.png) · [Decision gate](research/decision_gate.py) · [Repository instructions](AGENTS.md)

## 7. What must be proved next

1. Establish independent price and corporate-action verification, a reliable historical identity master and as-of financial coverage.
2. Expand to a dated, diverse historical population with explicit failure, exit, missingness and selection-bias coverage.
3. Test the investment hypotheses against appropriate market, industry and cash alternatives without tuning on the evaluation sample.
4. Demonstrate portfolio-risk and decision quality under unseen conditions before any paper-execution review.

**Research status: NO_ACTION.** This is a learning and evidence-driven investment research project; it does not provide an investment recommendation or operate a brokerage account.

</details>
