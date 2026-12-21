# Financial computing architecture

The installed Python API and JSON CLI share one implementation. All computations accept caller inputs. No production formula consults a model, a provider, a private directory or a Git revision.

```mermaid
flowchart TD
    A[Python API] --> C[Validation and calculation interface]
    B[JSON CLI] --> C
    S[Optional local MCP and SQLite monitor] --> C
    F[Future remote MCP and REST] -.-> C
    D[Caller or optional data provider] --> E[Normalized observations and provenance]
    E --> C
    C --> H[Python financial mathematics]
    H --> I[Unit, method and claim checks]
    I --> J[Structured results and diagnostics]
    R[Independent R verification] -.-> J
```

| Boundary | Owns | Constraints |
| --- | --- | --- |
| `openbb_company_research_tool` | Installed API, stdin, JSON serialization | Both console names route to the same entry point. Legacy ticker arguments explicitly load the old reporting stack. |
| `research/verification.py` | Schema, input validation, schedule, digest, provenance and typed comparisons | No dynamic formula evaluation or provider retrieval. [Contract](return-risk.md). |
| `research/core/math.py` and `finance.py` | Periodic returns, rates, risk, share ledger, WACC, enterprise-to-equity bridge, annual discounting | No experiment data, threshold, recommendation or distribution chosen by an AI. |
| `research/core/activity.py` and `business.py` | Reusable bar functions and bracketed reverse valuation | Data assembly is historical. SciPy loads only for a root. |
| `research/legacy`, `experiments` and `panel` | Policy assumptions, vetoes, earlier company selection, protocol replay and results | Compatibility aliases may load these on explicit historical calls. Replay needs a source checkout and its original evidence. |
| `research/statistics`, `valuation`, `risk` and `execution` | Existing studies and accounting primitives | Review and expose individual formulas after isolating assumptions. Study-level APIs remain outside the base verification contract. |
| `research-rs`, `validation` and `maintenance` | Rust orchestration, independent reference checks and local development state | No second production implementation. No execution path from submitted data into development tasks. |

Preserve `research/finance.py`, `scripts/research_math.py` and `research/decision_gate.py` as adapters. Keep ledger, policy and eligibility checks on historical paths. The compact wheel excludes experimental datasets and replay packages. Its public import is `openbb_company_research_tool`. The bundled `research` namespace remains a compatibility risk when a different distribution already owns that name, so use an isolated environment.

A first-party adapter may retrieve data only on an explicit request. Record instrument identity, point-in-time availability, unit, currency, upstream, transformations and digest before claiming independent verification. Two connectors to one feed count as one source. Never grant a future MCP client unrestricted paths, shell commands, network requests or credentials.

The [optional monitor](research-monitor.md) uses the Python SDK over stdio. It can read snapshots without a provider request. The operator may expose one separate append-only judgment tool. Data acquisition is owned by a scheduled process outside the MCP server. The FinanceToolkit adapter is optional and cannot change a registered kernel definition.

See the [pre-change audit](kernel-audit.md), [active roadmap](../roadmap/research-and-decision-science.md) and [independent import guards](../../validation/test_kernel_imports.py).

<details>
<summary>Superseded integration design and original historical gates at cda18ec</summary>

# Research core integration and scope

Status: incremental migration from EXP-004 (64b4638). This is a research
integration, not a production trading release.

## Ownership and actual boundaries

| Component | Owner / disposition |
| --- | --- |
| research/core/math.py | Python; canonical validated return, drawdown, Sortino |
| research/core/finance.py | Python; canonical total wealth, risk, DCF/WACC, scenarios |
| research/core/evidence.py | Python; negative eligibility only |
| research/__main__.py | Unified offline status and verified EXP-004 replay |
| research/experiments/ | Frozen research protocols and retrospective diagnostics; do not relocate or rewrite results casually |
| research/experiments/exp004/ledger.py | Experiment-specific three-asset fractional-index ledger; retain in experiment until generic contract and execution assumptions are validated |
| providers/ | Historical source adapters and contracts; maintain compatible entry points |
| validation/ | Independent R implementation, Python comparison, test fixtures |
| research-rs/ | Legacy CLI, validation, orchestration and report support |
| scripts/research_math.py, research/finance.py, research/decision_gate.py | Compatibility imports only, not second mathematical implementations |

The new entry point delegates to the existing experiment without changing
parameters, source digests, calculations or historical conclusions. The
legacy CLI is not yet an integrated consumer of every new research result.
The public entry is source-checkout based, not a claim that the legacy
installed console script has been replaced.

## Scope and architecture decisions

US equities and ETFs are the research focus. Freeze new A-share providers,
report/PDF/dashboard presentation, AI report review/training and UI work.
Preserve historical code, evidence and tests until a reviewed dependency
map proves safe retirement. Do not remove the installed legacy CLI or Rust
report crates in this migration. In a later explicit retirement PR, map
callers, configuration, tests and documentation, then remove unreachable
modules with a rollback tag or branch. No report or AI inference can
authorize an execution decision.

The original repository has multiple stacked PRs; a consolidated integration
branch descends from EXP-004 and targets main for review. Do not merge,
rewrite existing PR branches or delete them until the owner approves and
CI validates the integration. Keep the main branch protection enabled.

## Quality gates (separate from software tests)

- Daily price/source reconciliation: compare independently sourced matching
  instrument identities, exchange sessions, time zones and unadjusted price
  definitions. Record source, discrepancy, disposition and raw digests;
  mismatches unresolved means unverified.
- Corporate actions: reconcile issuer events, ex-dates, split bases, and
  dividend reinvestment identity before claiming complete total returns.
- Financial and macro information availability: use release/acceptance
  timestamps and versioned values, not period-end dates; disclose coverage.
- Mathematical acceptance: exact compatibility replay, synthetic boundary
  tests, independent numerical references. Reuse the existing mature
  libraries without new dependencies.
- Portfolio acceptance: compare feasible post-fill weights and risk to
  predeclared limits; report passive breaches separately. EXP-004 has zero
  active post-fill breaches but 248 close-update breaches, not a pass for
  continuous control. Risk buffers require a separately frozen protocol.
- Inference: annual and factor samples are small and retrospective. No
  untouched prospective evidence has passed. Synthetic Kelly stresses do
  not authorize real-security allocation.
- Execution: NO_ACTION and execution_allowed=false; no broker or orders.

Private data stays outside the checkout. CI tests only public material;
private replay is a separately recorded test. No further indicators should
be added ahead of these gates.

## Retired generated artifacts

The 100 generated A-share sample files (72 for 000001.SZ, 28 for
600519.SH) are removed from the active checkout, not from Git history.
Their contents remain at the pinned [historical sample archive](https://github.com/CruiseCao13/openbb-company-research-tool/tree/247d34ba050c9fbce921364938516edfbdf1ed7c/reports/samples).
The legacy sample gallery, its generator, and its artifact-link assertions
now distinguish active US samples from archived A-share examples. Existing
provider, report generation and mathematical tests remain; the old
A-share providers are compatibility-only (no new work).

</details>
