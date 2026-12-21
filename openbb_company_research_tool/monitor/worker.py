"""One local monitor per database. Bounded source work, durable cursor and restart."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from . import store, capture, feeds


def paths():
    root = Path(os.environ.get("OPENBB_MONITOR_HOME","~/.local/share/openbb-company-research-tool")).expanduser().resolve()
    return root, root/"watch.db"


def config():
    cfg = json.loads(Path(os.environ.get("OPENBB_WATCHLIST",Path(__file__).with_name("watchlist.json"))).read_text())
    companies = cfg["companies"]
    if not 1 <= len(companies) <= 100 or cfg["benchmark"] not in companies:
        raise ValueError("missing benchmark or invalid coverage")
    for ticker, meta in companies.items():
        if not re.fullmatch(r"[A-Z0-9.-]{1,12}",ticker) or not re.fullmatch(r"[0-9]{10}",meta["cik"]):
            raise ValueError("invalid ticker or CIK")
    if any(type(x) is not int or x < 15 for x in cfg["minutes"].values()):
        raise ValueError("invalid frequency")
    return cfg


def round_once(db, cfg, archive=None, services=None):
    from .analytics import publish
    start = time.monotonic()
    stamp = store.now()
    before = store.summary(db)["counts"]
    with db:
        for ticker, meta in cfg["companies"].items():
            prior = next((r for r in store.rows(db,"companies",ticker,5)
                          if r["entity_key"]=="issuer"),None)
            if prior and prior["payload"]["cik"] != meta["cik"]:
                raise ValueError("issuer changed, use a new isolated database")
            store.append(db, "companies", ticker, "issuer", meta, "configured", quality="UNVERIFIED")
    errors = capture.ingest(db,archive,cfg) if archive else {}
    refresh = feeds.refresh(db,cfg,services if services is not None else cfg["minutes"])
    with db:
        from .forward import settle
        state = publish(db,cfg)
        for ticker in cfg["companies"]:
            settle(db,ticker)
        after = store.summary(db)["counts"]
        result = dict(pid=os.getpid(), started=stamp, finished=store.now(),
                      seconds=round(time.monotonic()-start,3), archive_errors=errors, **refresh,
                      inserted={t:after[t]-before[t] for t in after}, by_company=state)
        result["status"] = ("FAILED" if set(state.values())=={"FAILED"} else
                            "PARTIAL" if errors or refresh["failed"] or set(state.values())!={"SUCCESS"} else "SUCCESS")
        store.append(db, "monitoring_logs","*",stamp,result,"local worker",computed=result["finished"])
    return result


def busy(path):
    try:
        with store.locked(path):
            return False
    except BlockingIOError:
        return True


def run(rounds=0, offline=False):
    root, path = paths()
    os.umask(0o077)
    with store.locked(path):
        db = store.connect(path)
        stop = root/"stop.request"
        stop.unlink(missing_ok=True)
        try:
            n, faults = 0, 0
            while not stop.exists():
                if shutil.disk_usage(root).free < 8*1024**3:
                    raise RuntimeError("disk reserve")
                try:
                    cfg = config()
                    services = list(cfg["minutes"])
                    if rounds >= 2 and n < 2:
                        # Separate the price/statement pass from publication feeds.
                        publications = {"news","policy","speeches"}
                        services = [s for s in services if (s in publications) == bool(n)]
                    result = round_once(db,cfg,os.environ.get("OPENBB_ARCHIVE"),[] if offline else services)
                    print(store.encode(result),flush=True)
                    n += 1
                    faults = 0
                    if rounds and n >= rounds:
                        return result
                    due = db.execute("SELECT min(due) FROM schedules WHERE due IS NOT NULL").fetchone()[0]
                    # Normal work follows feed deadlines. A finite startup check exercises
                    # the cache immediately, without defeating rate limits.
                    delay = 3 if rounds else max(60,min(1800,(due or time.time()+1800)-time.time()))
                except (OSError, ValueError, RuntimeError) as exc:
                    faults += 1
                    with db:
                        store.append(db,"monitoring_logs","*",store.now(),
                                     dict(status="FAILED",reason=type(exc).__name__),"worker")
                    if faults >= 3 or rounds:
                        raise
                    delay = 60 * 2**faults
                deadline = time.monotonic()+delay
                while not stop.exists() and time.monotonic()<deadline:
                    time.sleep(1)
        finally:
            db.close()


def control(command):
    root, path = paths()
    if command == "status":
        status = dict(running=busy(path), database_exists=path.exists())
        if path.exists():
            conn = store.connect(path,True)
            try:
                status.update(store.summary(conn))
            finally:
                conn.close()
        return status
    if command == "stop":
        if busy(path):
            (root/"stop.request").touch(mode=0o600)
            return dict(status="STOP_REQUESTED")
        return dict(status="STOPPED")
    if command != "start":
        raise ValueError("invalid worker action")
    if busy(path):
        return dict(status="ALREADY_RUNNING")
    config()
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (root/"monitor.log").open("ab") as log:
        proc = subprocess.Popen([sys.executable,"-m","openbb_company_research_tool.monitor.worker"],
                                stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                start_new_session=True, close_fds=True)
    for _ in range(60):
        if proc.poll() is not None:
            raise RuntimeError("worker exited at startup")
        if busy(path):
            return dict(status="STARTED",pid=proc.pid)
        time.sleep(.1)
    raise RuntimeError("no worker lease observed")


if __name__ == "__main__":
    run()
