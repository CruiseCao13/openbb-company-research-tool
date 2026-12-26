"""Local append-only evidence store. The connector never accepts SQL from a client."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

TABLES = """companies prices corporate_actions financial_statements financial_metrics valuations
macro_data events investment_theses verification_results research_snapshots ai_decisions
forward_outcomes monitoring_logs""".split()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def encode(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":"))


def fingerprint(obj):
    return hashlib.sha256(encode(obj).encode()).hexdigest()


def connect(path, read_only=False):
    path = Path(path).expanduser().resolve()
    if read_only:
        conn = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=10)
        conn.execute("PRAGMA query_only=ON")
    else:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=15)
        path.chmod(0o600)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        for table in TABLES:
            conn.execute(f"""CREATE TABLE IF NOT EXISTS {table}(
                seq INTEGER PRIMARY KEY, ticker TEXT NOT NULL, entity_key TEXT NOT NULL,
                event_at TEXT, published_at TEXT, collected_at TEXT NOT NULL, calculated_at TEXT,
                source TEXT NOT NULL, quality TEXT NOT NULL, digest TEXT NOT NULL,
                payload TEXT NOT NULL CHECK(json_valid(payload)))""")
            conn.execute(f"CREATE INDEX IF NOT EXISTS {table}_lookup ON {table}(ticker, entity_key, seq DESC)")
            for action in ("UPDATE", "DELETE"):
                conn.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_{action}
                   BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT, 'immutable evidence'); END""")
        conn.execute("CREATE INDEX IF NOT EXISTS accession_digest ON financial_statements(digest)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS decision_once ON ai_decisions(entity_key)")
        conn.execute("""CREATE TABLE IF NOT EXISTS schedules (
            name TEXT PRIMARY KEY, due REAL, failures INTEGER, cursor TEXT, error TEXT)""")
        conn.execute("PRAGMA user_version=1")
        conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def append(db, table, ticker, key, body, source, *, event=None, published=None,
           computed=None, collected=None, quality="LIMITED"):
    if table not in TABLES:
        raise ValueError("unknown collection")
    identity = fingerprint([ticker, key, event, published, source, quality, body])
    if table == "financial_statements" and db.execute(
            "SELECT 1 FROM financial_statements WHERE digest=?", (identity,)).fetchone():
        return False
    last = db.execute(f"""SELECT seq, digest FROM {table}
        WHERE ticker=? AND entity_key=? ORDER BY seq DESC LIMIT 1""", (ticker, key)).fetchone()
    if last and last["digest"] == identity:
        return False
    db.execute(f"""INSERT INTO {table}
        (ticker,entity_key,event_at,published_at,collected_at,calculated_at,source,quality,digest,payload)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (ticker, key, event, published, collected or now(), computed, source, quality, identity, encode(body)))
    return True


def rows(db, table, ticker, limit=1, history=False, known_at=None):
    if table not in TABLES or not 1 <= limit <= 5000:
        raise ValueError("unsupported query")
    args = [ticker]
    window = ""
    if known_at:
        window = " AND collected_at <= ? AND (published_at IS NULL OR published_at <= ?)"
        args += [known_at, known_at]
    sql = f"SELECT * FROM {table} WHERE ticker=? {window}"
    if not history:
        sql = f"""SELECT * FROM (SELECT *, ROW_NUMBER() OVER
            (PARTITION BY entity_key ORDER BY seq DESC) pos FROM ({sql})) WHERE pos=1"""
    order = "seq" if history else "COALESCE(published_at,event_at,collected_at)"
    records = db.execute(f"{sql} ORDER BY {order} DESC,seq DESC LIMIT ?", (*args, limit))
    return [{k: json.loads(row[k]) if k == "payload" else row[k] for k in row.keys() if k != "pos"}
            for row in records]


def summary(db):
    counts = {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
    last = rows(db, "monitoring_logs", "*", history=True)
    return dict(counts=counts, last_run=last[0]["payload"] if last else None,
                schedules=[dict(x) for x in db.execute("SELECT * FROM schedules ORDER BY name")])


@contextmanager
def locked(path):
    import fcntl
    p = Path(str(path)+".lock")
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with p.open("a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def copy_verified(source, target):
    """Backup or restore to a fresh destination only, including committed WAL pages."""
    dest = Path(target)
    if dest.exists():
        raise FileExistsError("refusing to replace a database")
    with tempfile.TemporaryDirectory(dir=dest.parent) as d:
        tmp = Path(d)/"snapshot.db"
        src, dst = connect(source, True), sqlite3.connect(tmp)
        try:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("integrity check failed")
            if not set(TABLES) <= {r[0] for r in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
                raise ValueError("unexpected schema")
        finally:
            src.close()
            dst.close()
        tmp.chmod(0o600)
        os.link(tmp, dest)
