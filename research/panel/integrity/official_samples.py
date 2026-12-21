"""Read only public vendor evaluation pages and advertised demo records.
No credentials, registrations or exports of licensed bulk tables.
"""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

SEP = "https://data.nasdaq.com/api/v3/datatables/SHARADAR/"
PROBES = {
    "crsp_guide": "https://www.crsp.org/wp-content/uploads/2023/09/CRSP_Sample_Data_and_Software_Guide.pdf",
    "crsp": "https://indexes.morningstar.com/research-data-products/crsp-us-stock-databases",
    "wrds_demo": "https://wrds-www.wharton.upenn.edu/demo/crsp/result/",
    "demo_extract": "https://wrds-www.wharton.upenn.edu/demo/crsp/data/",
    "wrds": "https://wrds-www.wharton.upenn.edu/pages/about/demo-wrds/",
    "sharadar": "https://data.nasdaq.com/databases/SEP/documentation?anchor=sample-data",
    "sep_demo": SEP + "SEP.json?ticker=IBM&date.gte=2018-09-01&date.lte=2018-12-31",
}


def now():
    return datetime.now(UTC).isoformat()


def retrieve(item):
    key, url = item
    log = {
        "id": key,
        "url": url,
        "method": "GET",
        "started_utc": now(),
        "http_status": None,
        "sha256": None,
        "attempt": "public preview",
    }
    try:
        req = Request(
            url, headers={"User-Agent": "OpenBB-Research-Source-Evaluation/1.0"}
        )
        try:
            result = urlopen(req, timeout=25)
        except HTTPError as error:
            result = error
        with result as r:
            data = r.read()
            log.update(
                http_status=r.status,
                final_url=r.geturl(),
                bytes=len(data),
                media_type=r.headers.get_content_type(),
                last_modified=r.headers.get("Last-Modified"),
                sha256=hashlib.sha256(data).hexdigest(),
            )
            if r.status >= 400:
                if r.headers.get_content_type() == "application/json":
                    error = json.loads(data).get("quandl_error", {})
                    log["service_error"] = error.get("code")
            else:
                (dest / key).write_bytes(data)
    except (OSError, ValueError) as e:
        log["error"] = str(e)[:180]
    log["completed_utc"] = now()
    return log


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    dest = parser.parse_args().output
    dest.mkdir(mode=0o700)
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(retrieve, PROBES.items()))
    (dest / "log.json").write_text(json.dumps(rows, indent=2) + "\n")
    for row in rows:
        print(
            row["id"],
            row["http_status"],
            row.get("media_type"),
            row.get("bytes"),
            row.get("error"),
        )
