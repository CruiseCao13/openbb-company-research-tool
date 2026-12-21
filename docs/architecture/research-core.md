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
