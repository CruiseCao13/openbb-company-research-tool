"""Launch the actual SDK server against disposable data, including both permissions."""
import asyncio
import os
import sys

import pytest
pytest.importorskip("mcp")
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openbb_company_research_tool.monitor import store


def test_stdio_authorization(tmp_path):
    path = tmp_path/"watch.db"
    db = store.connect(path)
    with db:
        for name in ("SPY","AAPL"):
            store.append(db,"research_snapshots",name,"snapshot",
                         dict(ticker=name,quote=dict(date="2020-01-02"),status="PARTIAL"),"fixture")
    key = store.rows(db,"research_snapshots","AAPL")[0]["digest"]
    db.close()

    async def exercise(enabled):
        args = ["-m","openbb_company_research_tool","mcp","serve"]
        if enabled:
            args.append("--allow-record")
        server = StdioServerParameters(command=sys.executable,args=args,
                                       env={"OPENBB_MONITOR_HOME":str(tmp_path)})
        async with stdio_client(server) as (rx,tx):
            async with ClientSession(rx,tx) as client:
                await client.initialize()
                names = {t.name for t in (await client.list_tools()).tools}
                assert ("record_ai_decision" in names) == enabled
                response = await client.call_tool("get_company_snapshot",{"ticker":"AAPL"})
                assert response.structuredContent["snapshot_id"] == key
                bad = await client.call_tool("get_market_data",{"ticker":"../../etc/passwd"})
                assert bad.isError
                if enabled:
                    created = await client.call_tool("record_ai_decision",dict(
                        ticker="AAPL",snapshot_id=key,model="synthetic unit test",action="WAIT",
                        reason="permission check",horizon_sessions=5,exposure=0.,round_trip_bps=0.,
                        thesis="fixture",invalidation="fixture",supporting=[],contrary=[]))
                    assert created.structuredContent["status"] == "RECORDED"
    asyncio.run(exercise(False))
    asyncio.run(exercise(True))
    db = store.connect(path,True)
    assert store.summary(db)["counts"]["ai_decisions"] == 1
    db.close()
