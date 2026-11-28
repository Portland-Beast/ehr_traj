"""Client helpers for a local synthetic demonstration using the official MCP SDK."""

import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def open_session(case_id, condition):
    params = StdioServerParameters(command=sys.executable, args=[
        "-m", "ehr_mcp", "--case", case_id, "--condition", condition],
        cwd=str(Path(__file__).resolve().parents[1]))
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            yield client


async def invoke(client, tool, arguments):
    response = await client.call_tool(tool, arguments)
    data = response.structuredContent
    if data is None:
        data = json.loads(response.content[0].text)
    return response.isError, data
