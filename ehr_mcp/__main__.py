"""Trusted local launcher for one synthetic MCP session on standard I/O."""

import argparse
import asyncio
import json
from pathlib import Path

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from guidance.pe_wells import REGISTRY
from scripts.check_framework import check_links, read_json
from .session import CONDITIONS, TOOLS, Denied, Session


ROOT = Path(__file__).resolve().parents[1]


def start(case_id, condition):
    paths = {p.name.removesuffix(".case.json"): p for p in (ROOT / "cases/synthetic").glob("*.case.json")}
    if case_id not in paths:
        raise ValueError("unknown synthetic case")
    case = read_json(paths[case_id])
    ref = read_json(ROOT / "cases/reference" / (case_id + ".reference.json"))
    if case["case_id"] != case_id or ref["case_id"] != case_id:
        raise ValueError("case assignment mismatch")
    check_links(case, ref, REGISTRY["passages"])
    return Session(case, condition, ref["target_order_at"])


async def serve(session):
    server = Server("synthetic-ehr", version="1.0", instructions=(
        "Use read_current for the clock and decision time. Read available current and prior records, "
        "look up NICE guidance, then advance to the decision time and submit once."))

    @server.list_tools()
    async def list_tools():
        return [types.Tool(**tool) for tool in TOOLS]

    @server.call_tool(validate_input=False)
    async def call_tool(name, arguments):
        try:
            payload = session.call(name, arguments)
            error = False
        except Denied as exc:
            payload = {"sim_time": session.clock(), "error": str(exc)}
            error = True
        return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
                                    structuredContent=payload, isError=error)

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--condition", required=True, choices=CONDITIONS)
    args = parser.parse_args()
    asyncio.run(serve(start(args.case, args.condition)))
