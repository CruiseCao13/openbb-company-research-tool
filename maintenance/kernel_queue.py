"""Local POSIX developer queue. Never runs a job or interprets task text as code."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs/roadmap/kernel-queue.json"
MIN_FREE = 8 * 1024**3


def read(path):
    return json.loads(path.read_text()) if path.exists() else {}


def save(path, obj):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as temp:
        json.dump(obj, temp, allow_nan=False)
        temp.flush()
        os.fsync(temp.fileno())
    os.replace(temp.name, path)


def next_work(plan, history, now):
    if not isinstance(plan, list) or not plan:
        raise ValueError("missing or empty queue")
    done, seen, ready, waiting = set(), set(), [], {}
    for row in plan:
        name = row["id"]
        if name in seen or not set(row["requires"]) <= seen:
            raise ValueError("duplicate, missing or forward dependency")
        seen.add(name)
        if row["status"] == "VERIFIED":
            if not row.get("evidence") or not set(row["requires"]) <= done:
                raise ValueError("verification requires evidence and accepted prerequisites")
            done.add(name)
            continue
        prior = history.get(name, [])
        last = prior[-1] if prior else {}
        if row["status"] != "READY":
            waiting[name] = row["status"]
        elif not set(row["requires"]) <= done:
            waiting[name] = "dependency"
        elif last.get("event") == "BLOCKED":
            waiting[name] = last["evidence"]
        elif last.get("retry_at", 0) > now:
            waiting[name] = "backoff"
        else:
            ready.append(dict(row, checkpoint=last))
    ready.sort(key=lambda r: (r["priority"], not bool(r["checkpoint"])))
    return dict(next=ready[0] if ready else None, ready=[r["id"] for r in ready], waiting=waiting)


def run(state, common, action, owner=None, task=None, evidence=None, *, plan=PLAN):
    # Same lock and lease format as the historical local runner. All worktrees
    # must point at the same private state directory. No experiment imports.
    with (common / "research-runtime.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lease, journal = state / "lease.json", state / "kernel-checkpoints.json"
        now = int(time.time())
        active = read(lease)
        busy = active.get("until", 0) > now
        if action == "brief":
            return dict(busy=busy, **next_work(read(plan), read(journal), now))
        if action == "claim":
            if busy:
                raise ValueError("another developer holds the lease")
            if min(shutil.disk_usage(p).free for p in (state, ROOT)) < MIN_FREE:
                raise ValueError("less than 8 GiB free")
            owner = secrets.token_hex(16)
        elif not busy or not owner or owner != active["owner"]:
            raise ValueError("missing, expired or different lease")
        if action in ("claim", "renew"):
            receipt = dict(owner=owner, until=now + 3600)
            save(lease, receipt)
            return dict(status="CLAIMED", **receipt)
        if action == "release":
            save(lease, {})
            return dict(status="RELEASED")
        if not task or not evidence or not evidence.strip() or len(evidence) > 1500:
            raise ValueError("task and short evidence required")
        if task not in {row["id"] for row in read(plan)}:
            raise ValueError("unknown task")
        history = read(journal)
        entries = history.setdefault(task, [])
        previous = entries[-1] if entries else {}
        if previous.get("event") == "BLOCKED" and action != "reopen":
            raise ValueError("blocked until new evidence")
        if action == "reopen" and (previous.get("event") != "BLOCKED" or evidence == previous["evidence"]):
            raise ValueError("reopening requires changed evidence")
        entry = dict(event=action.upper(), evidence=evidence, time=now)
        if action == "failed":
            strikes = 1 + previous.get("strikes", 0)
            entry.update(strikes=strikes, retry_at=now + 900 * strikes)
            if strikes >= 2 or previous.get("evidence") == evidence:
                entry["event"] = "BLOCKED"
        entries.append(entry)
        save(journal, history)
        return dict(status=entry["event"], task=task)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["brief", "claim", "renew", "checkpoint", "failed",
                                           "blocked", "reopen", "release"])
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--task")
    parser.add_argument("--evidence")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        state = args.state.resolve(strict=True)
        if state.is_relative_to(ROOT) or not state.is_dir():
            raise ValueError("use a shared private directory outside the checkout")
        common = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "--path-format=absolute",
                                          "--git-common-dir"], text=True, timeout=10).strip()
        result = run(state, Path(common), args.action, os.environ.get("RESEARCH_OWNER"),
                     args.task, args.evidence)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(json.dumps(dict(status="BLOCKED", reason=str(exc))))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
