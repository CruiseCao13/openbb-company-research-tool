"""Read-only access to receipted checkpoints, source bytes and the reviewed kernel."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DOCS = ROOT / "docs/runtime"
RUNTIME = ROOT / "scripts/research_runtime"
sys.path.insert(0, str(RUNTIME))
import worker

LOCK = worker.read(DOCS / "origin-lock.json")
HOME = Path(os.environ.get("RESEARCH_HOME", ROOT.parent)).resolve()
KERNEL = HOME / "integration"
DEFAULT_DAY = "2021-11-30"
PACKAGES = ("duckdb", "pyarrow", "pandas", "numpy", "scipy", "pydantic",
            "statsmodels", "exchange_calendars", "sklearn")


class Blocked(Exception):
    """Safe diagnostic, never includes exception text from a provider."""


def check(condition, message):
    if not condition:
        raise Blocked(message)


def kernel_ready():
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(KERNEL), *args], text=True,
            stderr=subprocess.DEVNULL, timeout=10
        ).strip()

    try:
        return (git("rev-parse", "HEAD") == LOCK["base"]
                and not git("status", "--porcelain", "--untracked-files=all")
                and (KERNEL / "research/decision/historical.py").is_file())
    except (OSError, subprocess.SubprocessError):
        return False


class Inputs:
    def __init__(self, data):
        self.data = Path(data).resolve() if data else HOME / "data"
        self.state = self.data.parent / "state"
        self.derived = self.data / "derived"
        self.ledger = worker.read(self.state / "ledger.json")
        self.hashes = {}
        self.sources = RUNTIME / "sources.json"

    def doctor(self):
        missing = [name for name in PACKAGES if not importlib.util.find_spec(name)]
        checks = dict(python=sys.version_info >= (3, 11), packages=not missing,
                      kernel=kernel_ready(), ledger=bool(self.ledger),
                      sources=worker.digest(self.sources) == LOCK["source_sha256"],
                      annuals=(self.derived / "fundamentals/drivers.parquet").is_file(),
                      prices=(self.data / "raw/yahoo-finance-data/stock_prices.parquet").is_file(),
                      actions=all((self.data / "raw/yahoo-finance-data" / f"stock_{kind}_events.parquet").is_file()
                                  for kind in ("dividend", "split")),
                      holdings=(self.data / "raw/sec-13f-holdings/holdings.csv").is_file(),
                      scores=(self.derived / "score/actions.parquet").is_file())
        rscript = Path(sys.executable).with_name("Rscript").is_file() or bool(shutil.which("Rscript"))
        return dict(checks=checks, missing_packages=missing, python=sys.version.split()[0],
                    rscript=rscript, provider="offline_archive", external_model="disabled",
                    health="READY" if all(checks.values()) else "LIMITED")

    def activate(self):
        info = self.doctor()
        check(info["checks"]["python"], "Python >= 3.11 required")
        check(not info["missing_packages"], "Missing packages: " + ", ".join(info["missing_packages"]))
        check(info["checks"]["kernel"], "Missing or dirty integration kernel " + LOCK["base"][:10])
        check(info["checks"]["sources"], "Source manifest digest mismatch")
        check(self.ledger, "Missing state/ledger.json next to data directory")
        sys.path.insert(0, str(KERNEL))

    def checkpoint(self, name):
        folder = self.derived / name
        if name not in self.hashes:
            receipt = self.ledger.get(name, {})
            check(receipt.get("status") == "DONE", "Incomplete checkpoint: " + name)
            check((folder / "result.json").is_file(), "Missing derived/" + name + "/result.json")
            check(worker.outputs(folder) == receipt.get("receipt"), "Changed checkpoint: " + name)
            self.hashes[name] = receipt["receipt"]
        return folder

    def raw(self, name):
        path = self.data / "raw" / name
        if name not in self.hashes:
            check(path.is_file() and not path.is_symlink(), "Missing raw/" + name)
            digest = worker.digest(path)
            check(digest == worker.read(self.sources)[name]["sha256"], "Source mismatch: " + name)
            self.hashes[name] = digest
        return path

    def status(self):
        check(self.ledger, "Missing state/ledger.json next to data directory")
        worker.DATA, worker.STATE = self.derived, self.state
        status = worker.brief()
        annual = worker.read(self.checkpoint("annual_review") / "result.json")
        totals = worker.read(self.checkpoint("roster_totals") / "result.json")
        total = annual["originals"] + totals["new_clocks_verified"]
        status["annual_clocks"] = dict(originals=total, missing_windows=annual["clocks"]["missing"],
                                       originals_checked=total - annual["original_clocks"]["missing"])
        check(status["annual_clocks"] == worker.read(DOCS / "roster-review.json")["raw_status"],
              "Annual clock review differs from saved checkpoint")
        status["source"] = "ledger + saved summaries, not a worker liveness check"
        return status
