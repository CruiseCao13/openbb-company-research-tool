# Bounded private research runtime

One invocation attempts the existing valuation → conditional review chain, with
no downloads, purchases, trading, model tuning or automatic merge. Python stdlib
is the only added runtime requirement. Reuses `fcntl`, `subprocess`, atomic JSON
state and existing canonical research commands instead of a new queue service,
mathematical engine or backtester. No new third-party dependency or license.

Keep config, data, logs and state outside the checkout. The config requires
`data`, `snapshot`, `bundle`, `base_ref`, `base_sha`. The first three are private
absolute directories from research/data/README.md and research/decision/README.md.
Pin the last two to a reviewed remote research branch revision. A changed base
blocks execution until a developer reconciles it. No automatic rebase.

    python scripts/research_runtime/run.py --config /private/config.json --state /private/runtime

One global advisory lock in Git's common directory serializes this runner across
worktrees. Other tools must respect the lock; it cannot prevent unrelated writers.
Inputs are read only. Each changed-evidence attempt gets fresh outputs. Successful,
blocked and failed fingerprints are not replayed unchanged. Failures back off for
one hour, including when inputs change. Interrupted RUNNING work is retained and
will not rerun unchanged; inspect logs and reconcile before a new source/input
revision. State replacement is atomic; journal is append only. No broker adapter.

Limits: 5 GiB disk floor, two numerical threads, 600 seconds per production stage,
45-second fetch. These are wall-time/thread controls, not an OS memory quota.
Hashing the private release is streaming but may be expensive for large archives.
The scheduler must run at most one attempt per invocation. No unbounded loop.
Private results must never be staged or uploaded. A missing input is BLOCKED,
a nonzero unexpected command exit is FAILED, completed commands are IMPLEMENTED.
VERIFIED requires directed engineering/math checks recorded separately;
SCIENTIFICALLY_VALIDATED requires a separate prespecified evidence review.

Scheduling uses the local Codex app, which also permits source review, independent
verification and a small commit per eligible task. The runner itself never commits
or pushes. Stop a blocked task until its evidence changes; choose another eligible
queue item. CI cannot attest to private data or investment validity.
