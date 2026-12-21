# Research archive

The [last complete pre-consolidation tree](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2) is an immutable parent of this branch. It retains the implementation, environments, tests, reports and adverse results together. Exact retrieval from a full clone works even after a branch is renamed.

```sh
git worktree add --detach ../historical-study 2f7b4635320231b27b7840a6c122426756480df2
```

| Historical material | Preserved paths |
|---|---|
| Cash flow forecast tests and their timing limits | [EXP-002](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/research/experiments/exp002_evidence) |
| SEC vintages, valuation and trend comparison | [EXP-003 protocol and results](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/research/experiments/exp003) |
| Exposure matching, joint shortfall and cost ledgers | [EXP-004 protocol and results](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/research/experiments/exp004) |
| Selection effects, incomplete security histories, portfolio results and statistical inference | [Panel, assumptions and evidence](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/research/panel) and [statistical tests](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/research/statistics) |
| Frozen decisions, rejected actions and independent risk controls | [Protocol and evidence](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/research/decision) and [review](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/research/risk) |
| Regression fixtures, independent R studies and original validation jobs | [Validation](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/validation) and [workflows](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/.github/workflows) |
| Generated company reports, training and grading | [Reports](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/reports) and [training](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/training) |
| Packaging, replay and branch history | [Original audit](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/docs/architecture/kernel-audit.md) and [maintenance queue](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2/maintenance) |

The original studies include unstable forecast improvements, sensitivity to sample selection, unresolved delisting returns and incomplete market provenance. Preserve the recorded comparisons and holdouts when interpreting those studies. Some historical runs require private captures. Git stores their public evidence only.

## Integration boundary

Reviewed main and the open branches at consolidation. [#1](https://github.com/CruiseCao13/openbb-company-research-tool/pull/1) through [#4](https://github.com/CruiseCao13/openbb-company-research-tool/pull/4) cover early cleanup, providers and formulas. The research sequence runs through [#6](https://github.com/CruiseCao13/openbb-company-research-tool/pull/6), [#7](https://github.com/CruiseCao13/openbb-company-research-tool/pull/7) and [#8](https://github.com/CruiseCao13/openbb-company-research-tool/pull/8). The retained implementation comes through [#12](https://github.com/CruiseCao13/openbb-company-research-tool/pull/12) and [#13](https://github.com/CruiseCao13/openbb-company-research-tool/pull/13). The separate [#11 runtime](https://github.com/CruiseCao13/openbb-company-research-tool/pull/11) and [#14 homepage](https://github.com/CruiseCao13/openbb-company-research-tool/pull/14) remain separate. No historical branch was merged or rewritten.

The active package retires the old ticker-to-report fallback, `cresearch` alias, autonomous scheduler, report training, duplicated pipelines and policy imports. Use the pinned tree for those commands. Changes to the active toolkit do not amend frozen research protocols.
