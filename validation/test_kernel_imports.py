"""Import boundaries are verified in a fresh interpreter with no experiment cache."""
from pathlib import Path
import subprocess
import sys


def test_no_historical_or_provider_imports():
    subprocess.run([sys.executable, "-I", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from research.core import activity, business, finance, math
from research.valuation import pricing
from research.risk import review
from research.execution import funding
blocked = ('research.experiments', 'research.panel', 'research.legacy', 'openbb',
           'yfinance', 'openai', 'providers', 'backtesting', 'duckdb')
assert not any(n == p or n.startswith(p + '.') for n in sys.modules for p in blocked)
assert pricing.bridge is finance.bridge
assert finance.bridge(100, 10, 20, 3) == (90, 30)
""", str(Path(__file__).resolve().parents[1])], check=True)


def test_preserved_experiment_imports_delegate():
    from research.core.activity import index_bars
    from research.core.finance import bridge
    from research.experiments.exp003 import valuation, replay
    from research.experiments.exp004 import kelly
    from research.risk.binary import bounded
    from research import finance
    from research.legacy import policy
    assert valuation.bridge is bridge and replay.index_bars is index_bars
    assert kelly.bounded is bounded
    assert finance.veto is policy.veto and finance.scenarios is policy.scenarios
