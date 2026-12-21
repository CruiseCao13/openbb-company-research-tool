# Offline kernel audit

This is the pre-change snapshot. Read each Git tree at the exact revision below. The inventory covered Python syntax trees, import sites, module symbols and lines, Rust and R symbols, SQL and dependency manifests. 349 distinct source and configuration blobs were inspected across these trees. Python counts include tests. This is a structural review with targeted formula tracing and reproductions. It does not certify every implementation or resolve dynamic imports.

| Ref | Full revision | Base | Python files | Disposition |
| --- | --- | --- | ---: | --- |
| main | `d9276ffc7991fffbf3510c5f5911ecdea4b2a248` | — | 20 | Legacy Rust and report tools, no research package |
| #1 | `7147b8fe1f4b52e05cdfba88280c5c7428e522ca` | main | 22 | Cleanup and retained artifacts |
| #2 | `3275aaa564f612182e6bb0dbddef6d5e724025e0` | #1 | 23 | Price path boundary checks |
| #3 | `17e051fd8c5845453bc27cfa649afb649bfd2fff` | #2 | 25 | Provider and fallback evidence |
| #4 | `40d1251c6f59fb4d1b1f16fc662b6e18fd0c188a` | #3 | 42 | First dataset, EXP-002 and math compatibility |
| #5 | `8532d3e19c3cc67474a25b80549fc624033ee482` | main | 20 | Merged homepage documentation |
| #6 | `1b4349fbf3f1a2c1244f3b2ba0e3b8ead7208a66` | #4 | 48 | EXP-003, DCF bridge and adjusted bars |
| #7 | `64b4638a0291ecaf9d2125147bd1a2c7eb533df3` | #6 | 56 | EXP-004, ledger, controls and synthetic binary test |
| #8 | `cda18ecf2f43465a3b11edfb2b8eeeb5cdcc285d` | main | 147 | Integrated kernel and conditional review |
| #9 | `247d34ba050c9fbce921364938516edfbdf1ed7c` | #8 | 67 | Merged dated evidence into #8 |
| #10 | `fbcb6a70305335326fa70765df10cc6a04a91cdb` | main | 20 | Merged public examples and diagrams |
| #11 | `2f9d2805e2187e92a016bfb6dd92c94c5e2c5679` | #8 | 188 | Sibling runtime, research CLI and private receipts |

Read the dependency chain as #1 → #2 → #3 → #4 → #6 → #7. Of the source and manifest paths added or modified relative to each current merge base, 29/33 for #4, 8/8 for #6 and 6/9 for #7 are byte-identical in #8. #5, #9 and #10 are already merged into their respective targets. #8 and #11 diverge at ff54d57 with five commits unique to #8 and 37 to #11. Of 79 research sources on #11, 72 have identical paths and bytes in #8. One newly added research file on #11 is data/rebuild_case.py. The integration tip has newer risk, statistical, valuation and historical code. Branch from #8, leave #11's pinned worktree intact and review any later port independently. No branch combination or protected ref update.

Reproduce comparisons with `git ls-tree -r REV`, `git diff --name-only BASE...REV`, `git rev-list --left-right --count A...B` and path/blob pairs. A merged head has no remaining three-dot delta against its target. Output counts are inventory metadata, never evidence of accuracy.

## Findings at cda18ec

| Area | Source and observed behavior | Disposition |
| --- | --- | --- |
| Returns | scripts/company_research_tool.py:627 drops missing prices before differencing. Core math.py:18/45/77 validates observations but the optional rolling schedule cannot prove a trading calendar. | Use an independent explicit schedule. Reject gaps, no filling or implicit date intersection. |
| Sharpe | scripts/company_research_tool.py:657 divides calendar CAGR minus annual RF by annual volatility. core/finance.py:57 uses arithmetic periodic returns, zero RF and 252. | Name the CAGR legacy ratio. Require annual effective RF and periods per year on the public route. |
| Risk | core/finance.py:39 rejects every asset if any variance is zero. Calling risk on columns [100,110,99] and [1,1,1] raised "undefined risk or correlation". | Retain valid metrics and isolate undefined ratios and correlations. |
| Distributions | core/finance.py:9 adjusts shares on splits and reinvests dividends. Line 28 uses inverse empirical loss quantiles and fractional tail mass. | Reuse both, declare basis, horizon and tail sign. Prevent adjusted-price double counting. |
| Valuation | finance.py:71 fixes five years. scenarios embeds random draws and market parameters. veto embeds limits. pricing.py and diagnostics.py import the EXP-003 bridge. | Share a variable-horizon discount kernel and an explicit path. Separate legacy assumptions and gates. |
| Imports | core/business.py:7 imports acquisition code and a fixed universe. core/activity.py:7–8 imports two experiments. Before isolation, importing these two modules loaded nine experiment modules. core/decision.py is EXP-004 orchestration. | Preserve historical adapters and freeze their replay inputs outside the calculation route. |
| Risk review | risk/review.py imports ledger EPS. risk/edge.py also reaches EXP-004's binary model. | Isolate numerical policy constants and the reference binary subproblem. No extension to portfolio advice. |
| Statistics | statistics/interface.py imports statsmodels and panel-specific estimators, limits and selection rules. The panel is needed for that study. | Retain the historical API separately. Do not advertise it as a general offline statistics service. |
| Execution | execution/__init__.py uses stdlib for funding, valuation of a book and outcomes. It has no brokerage endpoint. | Preserve as historical accounting. No orders. |
| Interfaces | pyproject.toml includes only the old package and requires providers, model clients, plotting and pytest. Old console scripts rely on unbundled files. #11's inputs.py checks a Git SHA, local ledger and archive. | Build a wheel with direct Python and JSON calls, then test it away from any checkout. |
| Rust and R | Rust orchestrates the CLI and legacy reports. R supplies independent references. | Keep production math in Python. No port without a benchmark. |

## Reuse and outstanding inventory

NumPy 2.3.5 (BSD-3-Clause) and pandas 2.2.3 (BSD-3-Clause) are the existing vector and index primitives. SciPy 1.17.0 (BSD-3-Clause) supplies bracketed roots. R 4.6.2 (GPL) runs separately. The existing build tools are setuptools 82.0.1 and wheel 0.47.0 (MIT). No new runtime library is needed. Verify against independent hand and R calculations. Production code must not import a report, a provider or an experiment to obtain these primitives. Public data access and redistribution remain source-specific.

The existing cash-flow bridge, WACC, DCF, inverse growth, sample risk, lower partial moment, covariance, drawdown, turnover and empirical tail calculations warrant reuse. The historical regressions, Brier diagnostics, portfolio budgets and synthetic binary exercise do not implement a general probability service, constrained optimizer or multi-asset Kelly solver. General dated cash-flow roots, TWR/MWR, attribution, inflation and FX adjustments, calibrated probability provenance and robust optimization require dedicated definitions before exposure. QuantLib, Empyrical, QuantStats, PyPortfolioOpt and Riskfolio-Lib remain comparison candidates when the corresponding contract is ready. No MCP or REST capability is claimed.
