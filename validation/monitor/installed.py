"""Check installed CLI exit status on an empty database and a partial offline fixture."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from openbb_company_research_tool.monitor import store


def run(directory, expected):
    exe = Path(sys.executable).parent/"openbb-research"
    env = dict(os.environ, OPENBB_MONITOR_HOME=directory)
    env.pop("OPENBB_WATCHLIST", None)
    env.pop("OPENBB_ARCHIVE", None)
    process = subprocess.run([exe,"monitor","once","--offline"], text=True, capture_output=True,
                             env=env, timeout=60)
    assert process.returncode == expected, (process.stderr, process.stdout)
    result = json.loads(process.stdout)
    assert result["attempts"] == 0
    return result


with TemporaryDirectory() as home:
    assert run(home, 2)["status"] == "FAILED"
    db = store.connect(Path(home)/"watch.db")
    with db:
        store.append(db,"prices","AAPL","2025-12-31",dict(close=100.,volume=10,feed="fixture"),
                     "synthetic CLI test",event="2025-12-31")
    db.close()
    partial = run(home, 0)
    assert partial["status"] == "PARTIAL"
    assert partial["by_company"] == {"AAPL":"PARTIAL","SPY":"FAILED"}
    print("Offline CLI distinguished empty and partial inputs without requesting data.")
