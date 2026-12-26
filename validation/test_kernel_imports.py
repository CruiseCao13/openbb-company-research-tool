"""Import boundaries are verified in a fresh interpreter with no experiment cache."""
from pathlib import Path
import subprocess
import sys


def test_no_historical_or_provider_imports():
    subprocess.run([sys.executable, "-I", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from research.core import activity, business, finance, math
from openbb_company_research_tool import dcf_path
blocked = ('research.experiments', 'research.panel', 'research.legacy', 'openbb',
           'yfinance', 'openai', 'providers', 'backtesting', 'duckdb')
assert not any(n == p or n.startswith(p + '.') for n in sys.modules for p in blocked)
assert dcf_path is finance.dcf_path
assert finance.bridge(100, 10, 20, 3) == (90, 30)
""", str(Path(__file__).resolve().parents[1])], check=True)
