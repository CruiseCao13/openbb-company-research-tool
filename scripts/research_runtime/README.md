# Historical research queue

From the topic worktree, run the following with the project interpreter.

    ../research-env/bin/python scripts/research_runtime/worker.py --status
    ../research-env/bin/python scripts/research_runtime/worker.py --drain

The first command reads saved results without contacting providers. The second
checks the remote, validates captures, and immediately runs each eligible task
in dependency order until no work is ready. One private queue, no daemon per
task. A successful drain only reports processing. The evidence standard is
tracked in docs/runtime/queue.json. The legacy research CLI status describes
its previous study.

## Inputs

Use a linked checkout named core, with sibling directories integration
(detached at the reviewed base in docs/runtime/origin-lock.json), research-env
(Python 3.13, requirements-review.txt, Rscript on PATH or alongside python),
data/raw (relative keys in sources.json and the original ff5_daily.json capture
receipt), data/derived and state. The later filing checks also require
the two separate index captures described in docs/runtime/disclosures.md. Do not put private files under Git.
The database, derived tables, quarantines, logs and interrupted work remain
local. Keep the source archive and matching factor capture together. A later
vendor release requires a separate review and new origin seals.

The existing release was adopted once by matching private summaries to
retrospective.json, checking all 53 sealed records and hashing each directory.
A new installation starts with empty derived and state directories. It must
reproduce the exact seals before assessment. Different floating-point results
or ordering may block a replay. Do not replace the reviewed seals to bypass
that check.

## Recovery and coordination

A development session first uses --claim and retains the returned owner token.
Pass --owner TOKEN to --drain, renew with --claim --owner TOKEN before one
hour and close with --release --owner TOKEN. If a different writer is active,
exit. The lease coordinates development sessions. The shared Git lock covers
each full drain across worktrees and is inherited by the task process. No
cooperative lock can prevent unrelated shell edits. Check the branch, PRs,
CI and working tree before making changes. The hourly recovery entry resumes
the same queue after interruption. It does not gate transitions between tasks.
If the kernel or topic changes, inspect the diff before continuing.

Each successful stage is hashed and published with a same-filesystem rename.
PREPARED resumes publication. Interrupted computation gets one restart.
Failures back off one hour, then block after the second attempt for the same
inputs. A failed dependency leaves unrelated work ready. Changed completed
artifacts are never overwritten. A source preflight failure backs off up to
24 hours. Stage logs are private. The disk floor is 8 GiB, two numerical
threads, 20 minutes per task and 45 seconds per Git command. Large DuckDB
writes use a 1,150 MB buffer limit. This is not an OS memory quota.

After the drain, select the next actionable question in docs/runtime/queue.json,
review upstream work, preserve a falsifiable comparison and validate the result.
Publish only reviewed code, methods and non-identifying summaries to the topic
branch with a remote-head check. The development session handles commits and
CI, never the numerical worker. No automated merges, trades or purchases.
A blocked question stays blocked until evidence changes. NO_ACTION.

## Previous release

run.py --config CONFIG --state STATE is the isolated legacy bundle replay.
Its missing inputs and earlier blocked attempts are preserved. It does not
operate the current queue. The new historical reconstruction has a different
population and cannot recover the private longitudinal release by renaming it.

## Follow-on work

A single drain discovers occupied quarters, manager batches, their summaries
and downstream annual tasks as their parent receipts are published. It
does not sleep between jobs. When calculations have finished and the queue
has open development items, the result is DEVELOPMENT_READY. Continue with
the first actionable entry of next_work in the same development session.
Record incompatible evidence, move past blocked questions and review the
next issue. A separate formation review is required before opening outcomes.
The recovery schedule is only a fallback for interrupted sessions. It cannot
keep an interactive development session alive after a service or quota stop.
