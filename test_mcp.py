"""Smoke test for mcp_server.py, over the same stdio connection Claude Desktop uses."""
import asyncio
import json
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

PROJECT = Path(__file__).resolve().parent


async def main() -> None:
    params = StdioServerParameters(
        command=sys.executable,                      # this venv's Python
        args=[str(PROJECT / "mcp_server.py")],
    )
    async with Client(params) as client:
        tools = await client.list_tools()
        print("Tools:", [t.name for t in tools.tools])

        for name, args in [("list_jobs", {}), ("list_bullets", {}),
                           ("score_job", {"job_id": "does_not_exist"})]:
            result = await client.call_tool(name, args)
            text = result.content[0].text if result.content else str(result)
            print(f"\n{name}({args}) ->\n{text[:300]}")

        if "--score" in sys.argv:  # costs one API call
            result = await client.call_tool("score_job", {"job_id": "03_sdet_test_automation_staff"})
            print("\nscore_job(03) ->\n", result.content[0].text[:400])


asyncio.run(main())