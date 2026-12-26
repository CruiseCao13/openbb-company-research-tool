"""Run outside the checkout using an installed monitor and SDK client. Read-only."""
import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    exe = Path(sys.executable).parent/"openbb-research"
    params = StdioServerParameters(command=str(exe), args=["mcp","serve"],
        env={"OPENBB_MONITOR_HOME":os.environ["OPENBB_MONITOR_HOME"],
             **{k:os.environ[k] for k in ["OPENBB_WATCHLIST"] if k in os.environ}})
    fixture = json.loads((Path(__file__).resolve().parents[2]/"examples/verify-returns.json").read_text())
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            names = {t.name for t in tools}
            assert len(names) == 16 and "record_ai_decision" not in names
            assert all(t.annotations.readOnlyHint for t in tools)
            results = {}
            for name in sorted(names):
                inputs = {"list_companies":{},"get_macro_data":{},
                          "compare_companies":{"tickers":["AAPL","SPY"]},
                          "verify_calculation":{"request":fixture}}.get(name,{"ticker":"AAPL"})
                reply = await session.call_tool(name,inputs)
                if reply.isError:
                    raise ValueError(name)
                result = reply.structuredContent
                assert isinstance(result,dict)
                results[name] = result
            snapshot = results["get_company_snapshot"]
            assert len(results["list_companies"]["companies"])==2
            assert snapshot["quote"]["close"]>0 and snapshot["field_inputs"]["fcf"]>0
            assert results["get_risk_analysis"]["data"]["checks"]["beta"]["status"]=="MATCH"
            assert results["get_company_events"]["records"]
            assert snapshot["valuation"]["equity_grid"]["status"] == "SUCCESS"
            assert snapshot["quote"]["date"] == "2025-12-31"
            assert results["verify_calculation"]["comparisons"]["max_drawdown"]["status"]=="MISMATCH"
            assert "SPY" in results["compare_companies"]["companies"]
            print(json.dumps(dict(tools=sorted(names), calls=len(results), snapshot=snapshot["snapshot_id"],
                company_count=len(results["list_companies"]["companies"]),
                status={k:r.get("status","RETURNED") for k,r in results.items()}),indent=2))


if __name__ == "__main__":
    asyncio.run(main())
