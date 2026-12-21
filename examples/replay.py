"""Create a private 2025 snapshot from pinned captures. No network or scheduler."""
from contextlib import closing
import json
import os
from pathlib import Path

from openbb_company_research_tool.monitor import analytics, capture, store

HERE = Path(__file__).resolve().parent


def replay():
    root = Path(os.environ["OPENBB_ARCHIVE"])
    path = Path(os.environ["OPENBB_MONITOR_HOME"]) / "watch.db"
    cfg = json.loads((HERE / "window.json").read_text())
    manifest = json.loads((HERE / "sources.json").read_text())
    if set(manifest) != set(capture.FILES):
        raise ValueError("incomplete study manifest")
    signature = store.fingerprint([cfg["companies"], cfg["as_of"], manifest])
    with store.locked(path), closing(store.connect(path)) as db:
        if db.execute("SELECT 1 FROM schedules WHERE name='study' AND cursor=?", (signature,)).fetchone() is None:
            if any(store.summary(db)["counts"].values()):
                raise ValueError("choose a new OPENBB_MONITOR_HOME for the study")
            with db:
                db.execute("INSERT OR REPLACE INTO schedules VALUES ('study',NULL,0,?,NULL)", (signature,))
        errors = capture.ingest(db, root, cfg, as_of=cfg["as_of"], manifest=manifest)
        if errors:
            raise ValueError(f"check the pinned input files {errors}")
        with db:
            for ticker, company in cfg["companies"].items():
                store.append(db, "companies", ticker, "issuer", company, "configured", quality="UNVERIFIED")
            status = analytics.publish(db, cfg)
            for ticker in status:
                snapshot = store.rows(db, "research_snapshots", ticker)[0]["payload"]
                if (snapshot["quote"]["date"] != cfg["as_of"] or not snapshot["risk"].get("checks")
                        or snapshot["risk"]["rate_source"]["date"] != cfg["as_of"]):
                    raise ValueError(f"incomplete sample for {ticker}")
            print(json.dumps(dict(status=status, rows=store.summary(db)["counts"])))


if __name__ == "__main__":
    replay()
