"""Download SEC Financial Statement Data Sets. One request at a time."""

from datetime import datetime, timezone
import os, hashlib, json, zipfile, time, sys, re
from pathlib import Path
from urllib.request import Request, urlopen

URL = "https://www.sec.gov/files/dera/data/financial-statement-data-sets/{}.zip"


def now():
    return datetime.now(timezone.utc).isoformat()


def acquire(code, dest):
    if not re.fullmatch(r"20[0-9]{2}q[1-4]", code):
        raise ValueError("invalid SEC quarter")
    dest.mkdir(parents=True, exist_ok=True)
    meta = dest / f"{code}.json"
    if meta.exists():
        raise FileExistsError(meta)
    target = dest / f"{code}.zip"
    rec = dict(
        source="SEC FSDS",
        url=URL.format(code),
        requested=now(),
        quarter=code,
        method="GET",
    )
    started = time.monotonic()
    tmp = dest / f"{code}.part"
    try:
        with (
            urlopen(
                Request(
                    rec["url"], headers={"User-Agent": os.environ["SEC_USER_AGENT"]}
                ),
                timeout=85,
            ) as res,
            tmp.open("xb") as fh,
        ):
            rec.update(
                status=res.status,
                version=res.headers.get("Last-Modified"),
                server_date=res.headers.get("Date"),
                final_url=res.url,
                request_id=res.headers.get("x-request-id"),
            )
            h = hashlib.sha256()
            while block := res.read(1024 * 1024):
                h.update(block)
                fh.write(block)
        rec.update(bytes=tmp.stat().st_size, sha256=h.hexdigest())
        with zipfile.ZipFile(tmp) as z:
            for f in ("sub.txt", "num.txt"):
                z.getinfo(f)
        tmp.rename(target)
        rec["result"] = "downloaded"
    except Exception as e:
        rec.update(result="failed", reason=str(e))
    rec.update(completed=now(), seconds=round(time.monotonic() - started, 3))
    meta.write_text(json.dumps(rec, indent=2) + "\n")
    print(
        code,
        rec["result"],
        rec.get("bytes", 0),
        rec.get("reason", ""),
        rec["seconds"],
        flush=True,
    )
    time.sleep(0.5)


if __name__ == "__main__":
    for code in sys.argv[2:]:
        acquire(code, Path(sys.argv[1]))
