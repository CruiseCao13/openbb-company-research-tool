"""One bounded offline valuation/review attempt. Private state stays outside Git."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
REQUIRED = {
    "data": ["cohort/quarters.parquet", "drivers/drivers.parquet", "quality/daily.parquet"],
    "snapshot": ["verified.duckdb", "v1/issuer_months.parquet", "sec/facts.parquet"],
    "bundle": ["case.json"],
}


def write(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    os.replace(temp, path)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True, timeout=30).strip()


def fingerprint(paths, revision):
    h = hashlib.sha256(revision.encode())
    missing = []
    for path in sorted(paths):
        h.update(str(path).encode())
        if not path.is_file():
            missing.append(str(path))
            h.update(b"MISSING")
            continue
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(chunk)
    return h.hexdigest(), missing


def run(config_file, state):
    config_file, state = config_file.resolve(), state.resolve()
    config = json.loads(config_file.read_text())
    sources = {k: Path(config[k]).expanduser().resolve() for k in REQUIRED}
    for path in [state, config_file, *sources.values()]:
        if path.is_relative_to(ROOT):
            raise ValueError("private config, inputs and state must stay outside checkout")
    if any(state.is_relative_to(p) or p.is_relative_to(state) for p in sources.values()):
        raise ValueError("state and inputs must not overlap")
    state.mkdir(parents=True, exist_ok=True)
    # Shared Git lock also serializes this runner across linked worktrees.
    common = Path(git("rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = ROOT / common
    with (common / "research-runtime.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"status": "BLOCKED", "reason": "writer_lock_busy", "action": "NO_ACTION"}
        return attempt(config_file, config, sources, state)


def attempt(config_file, config, sources, state):
    revision = git("rev-parse", "HEAD")
    paths = [config_file] + [p / f for k, p in sources.items() for f in REQUIRED[k]]
    # Include optional study inputs, and all snapshot/data files used by valuation.
    for source in sources.values():
        paths += [p for p in source.rglob("*") if p.is_file()]
    signature, missing = fingerprint(set(paths), revision)
    current = state / "state.json"
    previous = json.loads(current.read_text()) if current.exists() else {}
    if previous.get("fingerprint") == signature:
        # No retry of failed/blocked work without changed evidence or source.
        return {**previous, "status": "BLOCKED" if previous.get("status") == "RUNNING" else previous["status"],
                "skipped": "interrupted_attempt_requires_review" if previous.get("status") == "RUNNING" else "unchanged_inputs_and_revision"}
    now = time.time()
    if previous.get("retry_after", 0) > now:
        return {**previous, "skipped": "failure_backoff"}
    record = dict(status="IMPLEMENTED", action="NO_ACTION", execution_allowed=False,
                  source_revision=revision, fingerprint=signature,
                  started_at=datetime.now(timezone.utc).isoformat(), stages=[])
    blockers = []
    if git("status", "--porcelain"):
        blockers.append("dirty_checkout")
    if shutil.disk_usage(state).free < 5 * 1024**3:
        blockers.append("less_than_5_GiB_free")
    # Fetch only, never pull, merge or reset someone else's changes.
    try:
        subprocess.run(["git", "-C", str(ROOT), "fetch", "origin"], check=True,
                       capture_output=True, timeout=45)
        if git("rev-parse", config["base_ref"]) != config["base_sha"]:
            blockers.append("remote_base_changed_reconcile_before_writing")
    except (subprocess.SubprocessError, KeyError):
        blockers.append("remote_state_unavailable")
    if missing:
        blockers.append("private_inputs_missing")
        record["missing_files"] = missing
    if blockers:
        record.update(status="BLOCKED", blockers=blockers)
    else:
        destination = state / ("attempt-" + str(time.time_ns()))
        destination.mkdir()
        record["output_directory"] = str(destination)
        record["status"] = "RUNNING"
        write(current, record)
        env = {**os.environ, "OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2",
               "MKL_NUM_THREADS": "2", "VECLIB_MAXIMUM_THREADS": "2"}
        # Reuse production mathematics; no new formula or invented case.
        values = destination / "valuation"
        review_bundle = destination / "bundle"
        review_bundle.mkdir()
        for name in ("case.json", "panel.parquet", "matched.parquet"):
            source = sources["bundle"] / name
            if source.is_file():
                shutil.copy2(source, review_bundle / name)
        commands = [
            ["valuation", "--snapshot", str(sources["snapshot"]), "--drivers",
             str(sources["data"] / "drivers/drivers.parquet"), "--output", str(values)],
            ["review", "--snapshot", str(sources["snapshot"]), "--data", str(sources["data"]),
             "--bundle", str(review_bundle), "--output", str(destination / "review")],
        ]
        try:
            for args in commands:
                log = destination / (args[0] + ".log")
                with log.open("x") as output:
                    result = subprocess.run([sys.executable, "-m", "research", *args], cwd=ROOT,
                                            env=env, stdout=output, stderr=subprocess.STDOUT,
                                            timeout=600, start_new_session=False)
                record["stages"].append({"command": args[0], "exit_code": result.returncode})
                if result.returncode not in (0, 2):
                    raise RuntimeError(args[0] + " failed; inspect private log")
                if args[0] == "valuation":
                    shutil.copy2(values / "estimates.parquet", review_bundle / "estimates.parquet")
            result = json.loads((destination / "review/record.json").read_text())
            if result.get("action") != "NO_ACTION" or result.get("execution_allowed") is not False:
                raise RuntimeError("unexpected execution authority")
            record.update(status="BLOCKED" if result.get("status") == "BLOCKED" or result.get("blockers") else "IMPLEMENTED",
                          blockers=result.get("blockers", []),
                          scientific_status="NOT_VALIDATED")
        except (subprocess.SubprocessError, OSError, ValueError, RuntimeError) as error:
            record.update(status="FAILED", error=str(error), retry_after=now + 3600)
    record["finished_at"] = datetime.now(timezone.utc).isoformat()
    write(current, record)
    with (state / "journal.jsonl").open("a") as journal:
        journal.write(json.dumps(record, allow_nan=False) + "\n")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.config, args.state)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "IMPLEMENTED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
