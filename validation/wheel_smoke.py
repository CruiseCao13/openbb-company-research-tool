"""Run with python -I from an empty directory using only the installed wheel."""
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys

import openbb_company_research_tool as api
from research.core.finance import dcf_path
from research.core import business, activity
from research.core import finance
from research import verification

assert Path(api.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
assert not (Path.cwd() / ".git").exists()
assert all(find_spec(name) is None for name in ("openbb", "openai", "duckdb", "research.experiments",
                                               "backtesting", "exchange_calendars", "scipy"))
assert abs(float(finance.dcf(1., 0., .1, 0.)[0]) - 10.) < 1e-12
assert dcf_path is api.dcf_path
assert activity.activity and business.implied_growth
assert verification.verify_returns is api.verify_returns
request = json.loads(Path(sys.argv[1]).read_text())
result = api.verify_returns(request)
assert result["data_quality"] == "LIMITED"
assert {k: v["status"] for k, v in result["comparisons"].items()} == {
    "total_return": "MATCH", "max_drawdown": "MISMATCH",
    "sharpe": "DEFINITION_MISMATCH", "expected_shortfall": "MATCH",
}
for cmd in ("openbb-research",):
    exe = Path(sys.prefix) / "bin" / cmd
    report = json.loads(subprocess.check_output([exe, "doctor", "--json"], text=True))
    assert report["versions"]["duckdb"] is None and report["versions"]["numpy"]
    for subcommand, expected in (("verify", result), ("schema", api.request_schema()),
                                 ("capabilities", api.list_capabilities())):
        out = subprocess.run([exe, subcommand], input=json.dumps(request), text=True,
                             capture_output=True, timeout=30, check=True)
        assert not out.stderr
        assert json.loads(out.stdout) == expected
print("Wheel imports, isolated API and the JSON entry point agree.")
