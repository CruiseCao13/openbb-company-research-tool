# OpenBB Company Research Tool

![Five closes, a 2% total return and a −10% maximum drawdown](docs/homepage/wealth.svg)

[简体中文](README.zh-CN.md) · [Formulas](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/docs/architecture/return-risk.md) · [R reference](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/validation/return_risk.R) · [MCP guide](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/docs/architecture/research-monitor.md) · [MIT](LICENSE)

An open-source lab for learning financial mathematics. Work through a calculation by hand, reproduce it in Python and R, then ask an AI client to explain where two answers diverge.

> **Choose your version**　`main` retains the [4.3.0 research CLI](docs/cli_usage.md). The lab below uses the [4.5.0 research snapshot](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2) from [PR #13](https://github.com/CruiseCao13/openbb-company-research-tool/pull/13), including the offline kernel from [PR #12](https://github.com/CruiseCao13/openbb-company-research-tool/pull/12). Both changes are under review.

## How can a stock fall from $100 to $50 and still return 2%?

Start with one share. On the second day it splits two for one. On the last day each share pays a $1 dividend, reinvested at the close. This [synthetic exercise](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/examples/verify-returns.json) ignores taxes and fees.

| Close | Price | Wealth | What changed |
| --- | ---: | ---: | --- |
| 1 | $100 | $100 | One share at entry |
| 2 | $50 | $100 | Two shares after the split |
| 3 | $55 | $110 | A new peak |
| 4 | $49.50 | $99 | A 10% decline from the peak |
| 5 | $50 | $102 | Two shares worth $100 plus $2 in distributions |

**Total return** uses the endpoints, `102 / 100 − 1 = 2%`. **Maximum drawdown** needs the path, `99 / 110 − 1 = −10%`. A system that keeps only the first and last observations loses the second answer.

## Reproduce the calculation

Use Python 3.13 on macOS or Linux. Installation needs network access. The calculation runs offline without an API key, model or private database.

```sh
git clone --no-checkout https://github.com/CruiseCao13/openbb-company-research-tool.git openbb-lab
cd openbb-lab
git checkout --detach 2f7b4635320231b27b7840a6c122426756480df2
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install .
cresearch verify < examples/verify-returns.json
```

```python
import json
from pathlib import Path
from openbb_company_research_tool import verify_returns

request = json.loads(Path("examples/verify-returns.json").read_text())
result = verify_returns(request)
for name, claim in result["comparisons"].items():
    print(name, claim["status"], result["metrics"][name]["value"])
```

| Submitted claim | Verification | Explanation |
| --- | --- | --- |
| Total return of 2% | `MATCH` | Both the split and the dividend are included |
| Maximum drawdown of −5% | `MISMATCH` | Recomputed at −10%, a difference of −5 percentage points |
| Sharpe ratio of 1.52 | `DEFINITION_MISMATCH` | The claim uses compound annual growth. The kernel uses arithmetic excess returns. |

**Try changing one input.** Set the final `dividend` to zero in the Python example and rerun the original claims. Which answer changes? Which stays the same?

## Give an AI client a calculation to check

In the same environment, run `python -m pip install ".[monitor]"`. Point your MCP client at the absolute path of the installed `openbb-research` executable with arguments `["mcp", "serve"]`. The default session is read-only. Attach the example JSON and try this prompt.

> Call `verify_calculation` with the original JSON as `request`. Separate numerical disagreements from differences in definition. Cite the input digest and explain why data quality remains LIMITED. What evidence would authenticate the prices?

The example needs no market feed. Company snapshot queries require a populated local store. See the [client example](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/validation/monitor/client.py) and [permission tests](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/validation/monitor/test_mcp.py). A numerical match cannot validate a forecast. The project does not execute trades.

## Further study

- [Two DCF conventions](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/openbb_company_research_tool/monitor/dual.py) · Should the starting cash flow enter the discounted series?
- [Research archive](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d9276ffc7991fffbf3510c5f5911ecdea4b2a248/README.md) · Earlier architecture, a Microsoft valuation case, negative results and study limitations.
- [Source audit](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/docs/architecture/kernel-audit.md) · How the research branches differ in definitions and dependencies.
