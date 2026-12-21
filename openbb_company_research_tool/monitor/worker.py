"""Operator-invoked refresh with one writer, no daemon."""
import json
import os
from pathlib import Path
import re
import shutil
import time

from . import store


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
    from . import capture, feeds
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


def run(offline=False):
    root, path = paths()
    os.umask(0o077)
    with store.locked(path):
        if shutil.disk_usage(root).free < 8*1024**3:
            raise RuntimeError("disk reserve")
        db = store.connect(path)
        try:
            if db.execute("SELECT 1 FROM schedules WHERE name='study'").fetchone():
                raise ValueError("historical study is isolated from refresh")
            cfg = config()
            if cfg.get("as_of"):
                raise ValueError("use the historical replay for a fixed cutoff")
            result = round_once(db, cfg, os.environ.get("OPENBB_ARCHIVE"), [] if offline else None)
            print(store.encode(result))
            return result
        finally:
            db.close()


def status():
    _, path = paths()
    result = dict(running=busy(path), database_exists=path.exists())
    if path.exists():
        conn = store.connect(path, True)
        try:
            result.update(store.summary(conn))
        finally:
            conn.close()
    return result
