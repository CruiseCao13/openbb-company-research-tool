"""Drain ready research stages once, with crash-safe private receipts and one writer."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
HOME = REPO.parent
KERNEL = HOME / "integration"
RAW = HOME / "data/raw"
DATA = HOME / "data/derived"
STATE = HOME / "state"
LOCK = REPO / "docs/runtime/origin-lock.json"
YEARS = tuple(f"lock{y}" for y in range(2015, 2020))
QUARTERS = ("2015q3","2015q4","2016q1","2016q2","2016q3","2016q4","2017q1","2017q2")
# Explicit topological order. Every stage declares its immediate evidence and implementation.
PLAN = {
    "archive": ((), "panel.py"),
    "fundamentals": (("archive",), "panel.py"),
    "market": (("archive",), "history.py"),
    "forecast": (("fundamentals",), "cash.py"),
    "cash": (("forecast",), "cash.py"),
    "candidates": (("market","forecast"), "origins.py"),
    **{k: (("candidates",), "origins.py") for k in YEARS},
    "score": (YEARS, "score.py"),
    "study": (("score",), "study.py"),
    "verify": (("cash","study"), "verify.py check.R"),
    "audit": (("score",), "audit.py"),
    "catalog": (("cash","study","audit"), "catalog.py"),
    "selection": (("score",), "selection.py selection.R"),
    "filing_index": ((), "filings.py filing-index.json"),
    "master": ((), "master.py master.json"),
    "filing_review": (("filing_index","master","audit"), "filing_review.py"),
    "incidents": (("filing_review",), "incidents.py"),
    "managers": (("master","market"), "breadth.py capture.py holdings.json"),
    **{f"marks{i}": (("managers",),"breadth.py") for i in range(8)},
    "primary_clocks": (("incidents",), "primary.py"),
    "notice_scope": (("incidents",), "primary.py"),
    "additional_links": (tuple(f"marks{i}" for i in range(8)), "broader.py"),
    "additional_candidates": (("additional_links","candidates"),"broader.py"),
    "extra_prices": (("additional_candidates",),"broader.py"),
    **{"extra_"+k:(("extra_prices",),"broader.py") for k in YEARS},
    "extended_score": (tuple("extra_"+k for k in YEARS)+("score",),"extension.py"),
    "third_quotes": ((), "quotes_audit.py"),
    "triangulation": (("third_quotes","extra_prices"),"quotes_audit.py"),
    "extended_review": (("extended_score","primary_clocks","notice_scope"),"confirm.py"),
    "extended_verify": (("extended_score","notice_scope"),"confirm.py extension.R"),
    "withheld": (("additional_candidates","master"),"external.py capture.py holdings.json"),
    "mark_review": (("external_summary","extended_score"),"exceptions_check.py"),
    "annual_review": (("extended_review","primary_clocks","master"),"exceptions_check.py"),
    "pool": (("managers","additional_candidates"),"pool.py capture.py holdings.json"),
    "pool_candidates": (("pool_links","additional_candidates"),"pool.py broader.py origins.py"),
    "pool_prices": (("pool_candidates","extra_prices"),"pool.py broader.py"),
    **{"pool_"+k:(("pool_prices",),"pool.py origins.py") for k in YEARS},
    "issue_scope": (("extended_review",),"issue_scope.py"),
    "quote_dates": (("triangulation","score"),"quote_dates.py"),
    "pool_score": (tuple("pool_"+k for k in YEARS)+("extended_score",),"pool_score.py score.py"),
    "pool_verify": (("pool_score","notice_scope"),"pool_score.py confirm.py extension.R"),
    "pool_review": (("annual_review","pool_score","issue_scope"),"pool_review.py pool_score.py confirm.py"),
    "vintages": (("pool_review","annual_review"),"vintages.py"),
    "coverage_gap": (("pool_score","fundamentals"),"coverage_gap.py"),
    **{"statements_"+q:(("coverage_gap","vintages"),"census.py vintages.py") for q in QUARTERS},
    "statement_review": (tuple("statements_"+q for q in QUARTERS),"census.py statements.R"),
    "affiliate_review": (("coverage_gap",),"basis.py"),
    "clock_offsets": (("vintages",),"basis.py"),
    "extra_contrast": (("extended_verify",),"contrast.py selection.py selection.R"),
    "pool_contrast": (("pool_verify",),"contrast.py selection.py selection.R"),
    "selection_update": (("selection","extra_contrast","pool_contrast"),"contrast.py selection.py"),
}


TIERS = ("tier1","tier2")
for tier, before in zip(TIERS,("pool","tier1")):
    PLAN[tier] = ((before,),"roster.py pool.py capture.py holdings.json")
    PLAN[tier+"_candidates"] = ((tier+"_links",before+"_candidates"),"roster.py pool.py broader.py origins.py")
    PLAN[tier+"_prices"] = ((tier+"_candidates",before+"_prices"),"roster.py pool.py broader.py")
    for year in YEARS:
        PLAN[tier+"_"+year] = ((tier+"_prices",),"roster.py pool.py origins.py")


for tier in TIERS:
    PLAN["close_"+tier] = (tuple(tier+"_"+y for y in YEARS)+("pool_verify","vintages"),
        "closeout.py score.py confirm.py extension.R ../../docs/runtime/"+tier+"-lock.json")
PLAN["roster_totals"] = (("close_tier1","close_tier2","issue_scope"),"closeout.py")
PLAN["breach_dates"] = (("roster_totals","primary_clocks","filing_index","master"),"gate_review.py")
PLAN["statement_scope"] = (("statement_review","fundamentals"),"gate_review.py census.py")
PLAN["exit_register"] = (("notice_scope",),"gate_review.py")
PLAN["event_details"] = (("breach_dates",),"event_details.py item_bounds.R")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def outputs(path):
    if path.is_symlink() or not (path / "result.json").is_file():
        raise ValueError("incomplete checkpoint")
    files = sorted(path.iterdir())
    if any(x.is_symlink() or not x.is_file() for x in files):
        raise ValueError("unexpected checkpoint entry")
    return fingerprint({x.name: digest(x) for x in files})


def read(path):
    return json.loads(path.read_text()) if path.exists() else {}


def save(path, record):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        json.dump(record, f, indent=2, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def git(*args, root=REPO):
    return subprocess.check_output(["git", "-C", root, *args], text=True, timeout=45,
                                   env=dict(os.environ, GIT_TERMINAL_PROMPT="0")).strip()


@contextmanager
def writer(common):
    with (common / "research-runtime.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield lock


def check_revision(fetch=False):
    if fetch:
        git("fetch", "origin")
    sha = git("rev-parse", "HEAD")
    base = read(LOCK)["base"]
    if (git("status", "--porcelain") or git("status", "--porcelain", root=KERNEL)
            or git("rev-parse", "HEAD", root=KERNEL) != base
            or git("rev-parse", "origin/integration/research-core") != base
            or git("rev-parse", "@{u}") != sha):
        raise ValueError("review dirty checkout, upstream or kernel change")
    return sha


def source_key():
    manifest = HERE / "sources.json"
    if digest(manifest) != read(LOCK)["source_sha256"]:
        raise ValueError("unexpected source manifest")
    for name, ref in read(manifest).items():
        path = RAW / name
        if (not path.resolve().is_relative_to(RAW) or not path.is_file()
                or path.stat().st_size != ref["bytes"] or digest(path) != ref["sha256"]):
            raise ValueError("missing or changed source " + name)
    return fingerprint([digest(LOCK), digest(RAW / "ff5_daily.json")])


def key_for(name, source, ledger):
    deps, scripts = PLAN[name]
    return fingerprint([source, [digest(HERE / s) for s in scripts.split()],
                        [(d, ledger[d]["key"], ledger[d]["receipt"]) for d in deps]])


def child(name, tmp):
    # Imported from the pinned, separate, clean worktree by a fresh interpreter.
    import research
    if not Path(research.__file__).resolve().is_relative_to(KERNEL):
        raise RuntimeError("incorrect research revision")
    import panel
    if name == "archive":
        result = panel.filing_archive(RAW, tmp)
    elif name == "fundamentals":
        result = panel.fundamentals(DATA / "archive", tmp)
    elif name == "market":
        import history
        result = history.market(RAW, DATA / "archive", tmp)
    elif name == "forecast":
        import cash
        result = cash.forecast(DATA / "fundamentals", tmp)
    elif name == "cash":
        import cash
        result = cash.evaluate(DATA / "fundamentals", DATA / "forecast", tmp)
    elif name == "candidates":
        import origins
        result = origins.identify(DATA, tmp)
    elif name in YEARS:
        import origins
        result = origins.lock_year(DATA, DATA / "candidates", tmp, int(name[-4:]))
    elif name == "score":
        import score
        result = score.score(DATA, tmp)
    elif name == "study":
        import study
        result = study.fit(DATA, tmp)
    elif name == "verify":
        import verify
        result = verify.verify(DATA, tmp)
    elif name == "audit":
        import audit
        result = audit.audit(DATA, tmp)
    elif name == "catalog":
        import catalog
        result = catalog.build(DATA, RAW, tmp)
    elif name == "selection":
        import selection
        result = selection.evaluate(DATA, tmp)
    elif name == "filing_index":
        import filings
        result = filings.extract(RAW, tmp)
    elif name == "master":
        import master
        result = master.extract(RAW, tmp)
    elif name == "filing_review":
        import filing_review
        result = filing_review.check(DATA, tmp)
    elif name == "incidents":
        import incidents
        result = incidents.coverage(DATA, tmp)
    elif name == "managers":
        import breadth
        result = breadth.managers(DATA, RAW, tmp)
    elif name.startswith("marks") and name in PLAN:
        import breadth
        result = breadth.match(DATA, tmp, int(name[-1]))
    elif name == "primary_clocks":
        import primary
        result = primary.clocks(DATA, RAW, tmp)
    elif name == "notice_scope":
        import primary
        result = primary.exits(DATA, tmp)
    elif name in ("additional_links","additional_candidates","extra_prices"):
        import broader
        if name == "additional_links":
            result = broader.combined(DATA, tmp)
        elif name == "additional_candidates":
            result = broader.identify(DATA, tmp)
        else:
            result = broader.prices(DATA, RAW, tmp)
    elif name.startswith("extra_lock") and name in PLAN:
        import broader
        result = broader.form_year(DATA, tmp, int(name[-4:]))
    elif name == "extended_score":
        import extension
        result = extension.measure(DATA, tmp)
    elif name == "third_quotes":
        import quotes_audit
        result = quotes_audit.unpack(RAW,tmp)
    elif name == "triangulation":
        import quotes_audit
        result = quotes_audit.inspect(DATA,tmp)
    elif name == "extended_review":
        import confirm
        result = confirm.clock_check(DATA,RAW,tmp)
    elif name == "extended_verify":
        import confirm
        result = confirm.verify(DATA,tmp)
    elif name == "withheld":
        import external
        result = external.extract(DATA, RAW,tmp)
    elif name.startswith("comparison_") and name in discover(DATA):
        import external
        result = external.quarter(DATA,tmp,name.removeprefix("comparison_"))
    elif name == "external_summary":
        import external
        result = external.combine(DATA,tmp)
    elif name == "mark_review":
        import exceptions_check
        result = exceptions_check.marks(DATA,tmp)
    elif name == "annual_review":
        import exceptions_check
        result = exceptions_check.timing(DATA,RAW,tmp)
    elif name == "pool":
        import pool
        result = pool.prepare(DATA,RAW,tmp)
    elif name.startswith("pool_group_") and name in pool_jobs(DATA):
        import pool
        result = pool.match(DATA,tmp,int(name[-2:]))
    elif name == "pool_links":
        import pool
        result = pool.combine(DATA,tmp)
    elif name == "pool_candidates":
        import pool
        result = pool.identify(DATA,tmp)
    elif name == "pool_prices":
        import pool
        result = pool.prices(DATA,RAW,tmp)
    elif name.startswith("pool_lock") and name in PLAN:
        import pool
        result = pool.form(DATA,tmp,int(name[-4:]))
    elif name == "issue_scope":
        import issue_scope
        result = issue_scope.review(DATA,RAW,tmp)
    elif name == "quote_dates":
        import quote_dates
        result = quote_dates.review(DATA,RAW,tmp)
    elif name == "pool_score":
        import pool_score
        result = pool_score.measure(DATA,tmp)
    elif name == "pool_verify":
        import pool_score
        result = pool_score.verify(DATA,tmp)
    elif name == "pool_review":
        import pool_review
        result = pool_review.verify_scope(DATA,RAW,tmp)
    elif name=="vintages":
        import vintages
        result = vintages.audit(DATA,RAW,tmp)
    elif name=="coverage_gap":
        import coverage_gap
        result = coverage_gap.audit(DATA,RAW,tmp)
    elif name.startswith("statements_") and name.removeprefix("statements_") in QUARTERS:
        import census
        result = census.compare(DATA,RAW,tmp,name.removeprefix("statements_"))
    elif name=="statement_review":
        import census
        result = census.summarize(DATA,tmp)
    elif name=="affiliate_review":
        import basis
        result = basis.audit(DATA,RAW,tmp)
    elif name=="clock_offsets":
        import basis
        result = basis.clocks(DATA,tmp)
    elif name.partition("_")[0] in TIERS and (name in PLAN or name in pool_jobs(DATA,name.partition("_")[0])):
        import roster
        result = roster.evaluate(DATA,RAW,tmp,name)
    elif name in {"extra_contrast","pool_contrast"}:
        import contrast
        result = contrast.evaluate(DATA,tmp,name.split("_")[0])
    elif name=="selection_update":
        import contrast
        result = contrast.pooled(DATA,tmp)
    elif name in {"close_tier1","close_tier2"}:
        import closeout
        result = closeout.run(DATA,RAW,tmp,name.removeprefix("close_"))
    elif name=="roster_totals":
        import closeout
        result = closeout.totals(DATA,tmp)
    elif name=="breach_dates":
        import gate_review
        result = gate_review.events(DATA,tmp)
    elif name=="statement_scope":
        import gate_review
        result = gate_review.missing_facts(DATA,RAW,tmp)
    elif name=="exit_register":
        import gate_review
        result = gate_review.exits(DATA,RAW,tmp)
    elif name=="event_details":
        import event_details
        result = event_details.review(DATA,RAW,tmp)
    else:
        raise ValueError("unknown task")
    (tmp / "result.json").write_text(json.dumps(result, indent=2, default=int, allow_nan=False))
    if name in YEARS and digest(tmp / "result.json") != read(LOCK)["years"][name[-4:]]["sha256"]:
        raise ValueError("formation differs from reviewed manifest")


def launch(name, tmp, lock):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, [KERNEL, HERE])),
               OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2",
               VECLIB_MAXIMUM_THREADS="2", NUMEXPR_NUM_THREADS="2", PYTHONNOUSERSITE="1")
    cmd = [sys.executable, "-P", "-c",
           "import worker,sys; worker.child(sys.argv[1], worker.Path(sys.argv[2]))", name, str(tmp)]
    log = STATE / (tmp.name + ".log")
    with log.open("x") as f:
        proc = subprocess.Popen(cmd, stderr=subprocess.STDOUT, stdout=f, cwd=REPO, env=env,
                                pass_fds=(lock.fileno(),), start_new_session=True)
        try:
            if proc.wait(timeout=1200):
                raise ValueError("stage failed, inspect " + log.name)
        except BaseException:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            raise


def record(ledger, name, **fields):
    ledger[name] = dict(time=int(time.time()), **fields)
    save(STATE / "ledger.json", ledger)
    with (STATE / "journal.jsonl").open("a") as f:
        f.write(json.dumps(dict(task=name, **ledger[name])) + "\n")


def decide(old, key, target, now):
    if target.exists():
        if old.get("key") != key or old.get("receipt") != outputs(target):
            raise ValueError("existing evidence changed, inspect before a new release")
        return "saved"
    if old.get("status") == "DONE":
        raise ValueError("completed evidence missing")
    if old.get("key") == key and old["status"] in {"FAILED", "RUNNING"}:
        if old.get("attempt", 1) >= 2:
            return "blocked"
        if old["status"] == "FAILED" and now < old["time"] + 3600:
            return "backoff"
    return "run"


def discover(root):
    """Generate only approved follow-ons, using actual observed periods."""
    from datetime import date
    quarters = read(root/"withheld/result.json").get("quarters",[])
    jobs = {}
    for day in quarters:
        d = date.fromisoformat(day)
        if (d.isoformat()!=day or not "2014-03-31"<=day<="2019-09-30"
                or day[5:] not in {"03-31","06-30","09-30","12-31"}):
            raise ValueError("unexpected period")
        jobs["comparison_"+day] = (("withheld",),"external.py")
    if not jobs or len(jobs)!=len(quarters):
        raise ValueError("empty or duplicate periods")
    jobs["external_summary"] = (tuple(jobs),"external.py marks.R")
    return jobs


def pool_jobs(root,label="pool"):
    if label not in ("pool",*TIERS):
        raise ValueError("unknown group label")
    batches = read(root/label/"result.json").get("batches")
    if (not isinstance(batches,list) or not batches
            or any(type(i) is not int or not 0<=i<28 for i in batches)
            or sorted(set(batches))!=batches):
        raise ValueError("invalid manager groups")
    implementation = "pool.py" if label=="pool" else "roster.py pool.py"
    jobs = {f"{label}_group_{i:02d}":((label,),implementation+" breadth.py") for i in batches}
    jobs[label+"_links"] = (tuple(jobs),implementation)
    return jobs


def development():
    queue = read(REPO/"docs/runtime/queue.json")
    return [q["id"] for q in queue.get("next_work",[]) if q.get("status")=="READY"]


def work():
    """Resume at the first unprocessed parent, then dispatch its ready children in this pass."""
    for name in tuple(PLAN):
        if name.startswith("comparison_") or name=="external_summary" or any(
                name.startswith(prefix+"_group_") or name==prefix+"_links" for prefix in ("pool",*TIERS)):
            continue
        yield name, PLAN[name]
        if name in ("withheld","pool",*TIERS) and (DATA/name/"result.json").exists():
            jobs = discover(DATA) if name=="withheld" else pool_jobs(DATA,name)
            for key,recipe in jobs.items():
                PLAN[key] = recipe
                yield key,recipe


def drain(lock):
    ledger = read(STATE / "ledger.json")
    checks = read(STATE / "preflight.json")
    now = int(time.time())
    if checks.get("retry_after", 0) > now:
        return dict(status="BLOCKED", reason=checks["reason"], retry_after=checks["retry_after"])
    try:
        head = check_revision(fetch=True)
        source = source_key()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        count = checks.get("failures", 0) + 1
        event = dict(status="BLOCKED", failures=count, reason=str(exc),
                     retry_after=now + min(86400, 900 * 2**min(count, 7)))
        save(STATE / "preflight.json", event)
        return event
    if checks:
        save(STATE / "preflight.json", {})
    done, ran, blocked = set(), [], {}
    for name, (deps, _) in work():
        if not set(deps) <= done:
            blocked[name] = "dependency"
            continue
        target = DATA / name
        old = ledger.get(name, {})
        key = key_for(name, source, ledger)
        try:
            decision = decide(old, key, target, time.time())
        except ValueError as exc:
            blocked[name] = str(exc)
            continue
        if decision == "saved":
            if old["status"] == "PREPARED":
                record(ledger, name, key=key, revision=head, status="DONE", receipt=old["receipt"])
            done.add(name)
            continue
        if decision != "run":
            blocked[name] = decision
            continue
        if shutil.disk_usage(DATA).free < 8 * 1024**3:
            blocked[name] = "free disk below 8 GiB"
            continue
        if check_revision() != head:
            raise ValueError("revision changed during drain")
        attempt = old.get("attempt", 0) + 1 if old.get("key") == key else 1
        meta = dict(key=key, revision=head, attempt=attempt)
        if old.get("status") == "PREPARED":
            tmp = DATA / old["temp"]
            if tmp.parent != DATA or old["key"] != key or outputs(tmp) != old["receipt"]:
                raise ValueError("inspect interrupted publication")
        else:
            tmp = Path(tempfile.mkdtemp(prefix="." + name + "-", dir=DATA))
            record(ledger, name, **meta, status="RUNNING", temp=tmp.name)
            ran.append(name)
            try:
                launch(name, tmp, lock)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                record(ledger, name, **meta, status="FAILED", reason=str(exc), temp=tmp.name)
                blocked[name] = str(exc)
                continue
            receipt = outputs(tmp)
            record(ledger, name, **meta, status="PREPARED", temp=tmp.name, receipt=receipt)
        if check_revision() != head or target.exists():
            raise ValueError("checkout or destination changed")
        tmp.rename(target)
        record(ledger, name, **meta, status="DONE", receipt=ledger[name]["receipt"])
        done.add(name)
    pending = development()
    result = dict(status="BLOCKED" if blocked else "DEVELOPMENT_READY" if pending else "DRAINED",
                  next_work=pending, revision=head,
                  completed=len(done), ran=ran, blocked=blocked, time=int(time.time()))
    save(STATE / "last.json", result)
    return result


def status():
    ledger = read(STATE / "ledger.json")
    last = read(STATE / "preflight.json") or read(STATE / "last.json")
    score = read(DATA / "score/result.json")
    review = read(DATA / "extended_review/result.json")
    extra = read(DATA / "extended_score/result.json")
    pool = read(DATA / "pool_score/result.json")
    latest = read(DATA / "pool_review/result.json")
    totals = read(DATA/"roster_totals/result.json") if ledger.get("roster_totals",{}).get("status")=="DONE" else {}
    resolved = read(DATA / "issue_scope/result.json")
    counts = pool.get("distinct_counts",extra.get("distinct_counts",{}))
    previous = read(DATA / "primary_clocks/result.json")
    clocks = review.get("clocks",{})
    fresh = latest.get("clocks",{})
    unknown = resolved.get("still_unresolved",review.get("unknown_windows",0))
    return dict(last_check=last, next_work=development(), checkpoints={k:ledger.get(k,{}).get("status","pending") for k,_ in work()},
                cash_pairs=read(DATA / "cash/result.json").get("pairs"),
                outcomes=totals.get("observed",counts.get("observations",score.get("observed"))),
                firms=totals.get("firms",counts.get("issuers",score.get("issuers"))),
                candidate_firms=totals.get("candidate_issuers",counts.get("screened_issuers")),
                roster_r=totals.get("r_check"),
                actions=totals.get("actions",sum(r.get("actions",0) for r in (score,extra,pool))),
                pool_r=read(DATA/"pool_verify/result.json").get("status"),
                extension_r=read(DATA/"extended_verify/result.json").get("status"),
                strict=score.get("strict_origins"), r_check=read(DATA / "verify/result.json").get("status"),
                selection_controls=read(DATA/"selection_update/result.json").get("control_observations",
                    read(DATA / "selection/result.json").get("control",{}).get("observed")),
                budget_misses=totals.get("missed_holds",sum(r.get("missed_holds",0) for r in (score,extra,pool))),
                missing_primary_times=read(DATA/"vintages/result.json").get(
                    "missing_windows",clocks.get("missing_primary",0)+fresh.get("missing_primary",0)),
                conflicting_time_windows=previous.get("conflicts",0)+sum(
                    c.get("wall_clock_conflict",0) for c in (clocks,fresh)),
                unresolved_notice_windows=unknown+latest.get("remaining_windows",0)+totals.get("new_notice_windows",0),
                authenticated_exit_returns=resolved.get("authenticated_exit_returns"),
                independent_certifications=read(DATA/"triangulation/result.json").get("independent_certifications"),
                scientific_review="BLOCKED", scientifically_validated=False, action="NO_ACTION")


def brief():
    record = status()
    checkpoints = record.pop("checkpoints")
    last = record.pop("last_check")
    record["completed"] = sum(v=="DONE" for v in checkpoints.values())
    record["running"] = [k for k,v in checkpoints.items() if v=="RUNNING"]
    record["failed"] = [k for k,v in checkpoints.items() if v=="FAILED"]
    record["pending"] = sum(v=="pending" for v in checkpoints.values())
    completed = [r["time"] for r in read(STATE/"ledger.json").values()
                 if r.get("status")=="DONE" and "time" in r]
    record["last_completion_unix"] = max(completed,default=None)
    record["last_check_unix"] = last.get("time")
    record["last_pass"] = last.get("status")
    record["last_blocks"] = last.get("blocked",{})
    return record


def main():
    parser = argparse.ArgumentParser()
    op = parser.add_mutually_exclusive_group(required=True)
    for arg in ("drain", "status", "brief", "claim", "release"):
        op.add_argument("--" + arg, action="store_true")
    parser.add_argument("--owner")
    args = parser.parse_args()
    if args.status:
        return status()
    if args.brief:
        return brief()
    os.umask(0o077)
    with writer(Path(git("rev-parse", "--path-format=absolute", "--git-common-dir"))) as lock:
        STATE.mkdir(exist_ok=True)
        DATA.mkdir(exist_ok=True, parents=True)
        lease = STATE / "lease.json"
        prior = read(lease)
        if prior.get("until", 0) > time.time() and args.owner != prior["owner"]:
            return dict(status="BLOCKED", reason="another developer holds the lease")
        if args.claim:
            owner = args.owner or secrets.token_hex(12)
            save(lease, dict(owner=owner, until=int(time.time())+3600))
            return dict(status="CLAIMED", owner=owner)
        if args.release:
            if not args.owner or args.owner != prior.get("owner"):
                raise ValueError("incorrect lease")
            save(lease, {})
            return dict(status="RELEASED")
        return drain(lock)


if __name__ == "__main__":
    try:
        report = main()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        report = dict(status="BLOCKED", reason=str(exc))
    print(json.dumps(dict(report, action="NO_ACTION"), indent=2))
    sys.exit(2 if report.get("status") == "BLOCKED" else 0)
