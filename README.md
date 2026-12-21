# OpenBB Company Research Tool

## Evidence-first investing · Quantitative Research & Decision Science Engine

A research system for a deceptively difficult question: **when does available evidence justify committing capital, and when is doing nothing the better decision?**

The project brings together corporate finance, statistical inference, market conditions and portfolio risk. Its purpose is not to generate a convincing AI report, predict a price with false precision, or treat a profitable backtest as proof of sound judgment.

> **Research only — BLOCKED / NO_ACTION.** Live trading is prohibited. No broker connection or orders. The main branch currently contains the legacy research CLI; the integrated Python research engine and the findings below are a [development preview](https://github.com/CruiseCao13/openbb-company-research-tool/pull/8).

[Research architecture](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/docs/architecture/research-core.md) · [Decision protocol](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/research/DECISION.md) · [Historical results](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/research/experiments/exp004/results.json) · [Broad-panel protocol](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/research/panel/PROTOCOL.md) · [Core development PR](https://github.com/CruiseCao13/openbb-company-research-tool/pull/8)

![Research architecture: observations, evidence, models, comparison, risk gates and paper review](docs/homepage/research-architecture.svg)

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

This is a **target architecture**, not a claim that every box is production-ready. The indicated paths show intended information flow. New or contradictory observations trigger a fresh review without rewriting historical evidence.

The opening architecture figure maps the flow from three distinct observation categories to the evidence layer, shared research models, alternative comparison and risk gates. Unverified inputs must be revisited before deployment.

## 3. How a decision is derived

The following decision tree is the intended **research eligibility policy**. The present engine implements a conservative negative gate; it does not yet generate eligible live or paper orders.

![Decision tree: failed or unknown evidence, valuation, comparative utility, risk and validation conditions lead to NO_ACTION](docs/homepage/decision-policy.svg)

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

### Worked example — Microsoft, 31 December 2024

![Microsoft historical DCF sensitivity: 341.36, 261.99 and 211.66 USD per share](docs/homepage/microsoft-valuation.svg)

This is an actual **historical research result** from [EXP-004](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/research/experiments/exp004/results.json), not a current quote or an investment recommendation.

| Step | Evidence and judgment |
| --- | --- |
| Observe | Historical risk-free-rate proxy 4.55%; price-only beta 1.184; reported common shares 7.435 billion. |
| Model | Change the assumed equity risk premium from 3.5% to 5.0% to 6.5%; scenario values are $341.36, $261.99 and $211.66 per share. |
| Challenge | Terminal value accounts for 70.48%–79.89% of enterprise value; valuation is highly assumption-sensitive. |
| Compare | The separate matched-risk strategy experiment shows no reliable advantage; all three HAC intervals include zero. |
| Veto | Independent quote reconciliation, complete corporate actions, historical as-of financial vintages and prospective validation are not established. |
| Decide | **BLOCKED / NO_ACTION**. Record the missing evidence rather than manufacture a buy signal. |

A second example tests the owner's market-activity hypothesis: in 72 company-month observations, unusually active declines (7) underperformed ordinary declines (12) by 1.66 percentage points on the defined subsequent relative-return measure; the bootstrap interval was −5.66 to +2.19 points. The hypothesis is **not established**, not silently discarded. [Read the frozen protocol and limitations](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d372a783bd31db68930c063e1832017c9bfeec20/research/DECISION.md).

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

## 7. What must be proved next

1. Establish independent price and corporate-action verification, a reliable historical identity master and as-of financial coverage.
2. Expand to a dated, diverse historical population with explicit failure, exit, missingness and selection-bias coverage.
3. Test the investment hypotheses against appropriate market, industry and cash alternatives without tuning on the evaluation sample.
4. Demonstrate portfolio-risk and decision quality under unseen conditions before any paper-execution review.

**Research status: NO_ACTION.** This is a learning and evidence-driven investment research project; it does not provide an investment recommendation or operate a brokerage account.
