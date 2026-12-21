# Maintenance rules

Keep the name OpenBB Company Research Tool. Start with the [developer guide](docs/development.md), the [metric contract](docs/architecture/return-risk.md) and the [archive](docs/archive.md). Use English for public documentation, examples and interfaces.

- Change the toolkit for a concrete research need, a defect or an explicit maintenance request. Keep production formulas in Python. Reuse tested libraries through narrow adapters and document versions, licenses, assumptions and limitations. Keep imports independent of data services.
- Preserve computational, data-quality and reference statuses separately. Reject accidental changes to price basis, calendar, annualization, filing cutoff, cash-flow claim or numerical tolerance. Add a hand-checkable counterexample before correcting a definition. Preserve adverse outcomes.
- Keep private captures, secrets, databases and generated local runs outside Git. Check usage rights before publication. Only publish reviewed summaries. Never add trading, background collection or unattended development as a side effect of running tests or installing the package.
- Default to local read-only MCP. Test authorized writes only on disposable fixtures. Never pass external text to a shell or execute financial input as code.
- Fetch upstream and inspect open changes before editing. Use an isolated branch with one writer. Preserve historic protocols and the archive commit. Do not force-push, rewrite history, merge automatically or change branch protection.
- Run relevant offline checks and installed examples. Verify generated figures and public links. For a source or algorithm change, rerun the pinned study when authorized inputs are available. Report missing inputs and measurements that could not be repeated. Document any compatibility change in the pull request.

There is no active development queue. Review and acceptance precede any release.
