"""Check the live real-case adapter with MCP's stdio client. No model or remote service."""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from .live_store import Store

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {"read_current", "list_history", "search_history", "read_record", "advance_time", "lookup_guidance", "submit_answer"}


class AuditFailure(Exception):
    pass


def check(value, reason):
    if not value:
        raise AuditFailure(reason)


def safe_failure(error):
    if isinstance(error, AuditFailure):
        return str(error)
    for cause in getattr(error, "exceptions", ()):
        message = safe_failure(cause)
        if message:
            return message
    return None


def verify_exchange(store, run_id, after, name, arguments, fields, failed):
    events = store.events(run_id, after)
    start, finish = events[:2]
    check(start["type"] == "call_started" and start["arguments"] == arguments, "journal request mismatch")
    check(finish["type"] == ("call_failed" if failed else "call_returned"), "journal reply status mismatch")
    check(start["tool"] == finish["tool"] == name and start["call_id"] == finish["call_id"], "journal pairing mismatch")
    check(finish["result"] == fields and finish["seq"] == start["seq"] + 1, "journal reply content mismatch")


@asynccontextmanager
async def adapter(run_id, db):
    params = StdioServerParameters(command=sys.executable, args=[
        str(ROOT / "ehr_mcp" / "live_stdio.py"), "--run-id", run_id, "--db", str(db)
    ], cwd=str(ROOT))
    # Keep individual records and errors out of test runner logs.
    with open(os.devnull, "w") as quiet:
        async with stdio_client(params, errlog=quiet) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=30),
                                     client_info=types.Implementation(name="Local protocol QA", version="1")) as session:
                await session.initialize()
                # initialize sends a notification without an acknowledgement.
                # Wait for the first request/reply before reading the journal.
                await session.list_tools()
                yield session


async def call_and_check(client, store, run_id, name, arguments, failed=False):
    cursor = store.events(run_id)[-1]["seq"]
    reply = await client.call_tool(name, arguments)
    check(bool(reply.isError) == failed, "unexpected protocol result")
    fields = reply.structuredContent
    if fields is None:
        fields = json.loads(reply.content[0].text)
    verify_exchange(store, run_id, cursor, name, arguments, fields, failed)
    return fields


async def verify(db):
    store = Store(db)
    # Select an existing real alias without writing any identifiers or raw
    # case material into the test fixtures, terminal or a shared journal.
    source = ROOT / "local_work" / "real-replay" / "cases.js"
    bundle = json.loads(source.read_text().partition("=")[2].strip().removesuffix(";"))
    case = bundle["cases"][0]["id"]
    completed = store.create_run(case, "full_history")["id"]
    interrupted = store.create_run(case, "current_only")["id"]
    immediate = store.create_run(case, "current_only")["id"]
    async with adapter(completed, db) as client:
        tools = {tool.name for tool in (await client.list_tools()).tools}
        check(tools == EXPECTED, "available tool list changed")
        run = store.get_run(completed)
        check(run["status"] == "connected" and run["client_name"] == "Local protocol QA", "client was not bound")
        for name, arguments in [
            ("read_current", {}), ("list_history", {}), ("search_history", {"query": "DVT"}),
            ("lookup_guidance", {"query": "NG158-1.1.17-T2"}),
        ]:
            await call_and_check(client, store, completed, name, arguments)
        await call_and_check(client, store, completed, "read_current", {"unassigned_patient": True}, failed=True)
        await call_and_check(client, store, completed, "advance_time", {"to_boundary": True})
        page = await call_and_check(client, store, completed, "read_current", {"source":"hosp/labevents","limit":50})
        check(page["records"], "no released real laboratory measurements")
        measure = page["records"][0]
        fields = await call_and_check(client, store, completed, "read_record", {"evidence_id":measure["evidence_id"]})
        check(fields["record"]["value"] == measure["value"] and fields["total_chars"] == measure["text_length"],
              "structured record detail changed")
        receipt = await call_and_check(client, store, completed, "submit_answer", {"choice": "abstain"})
        check(receipt.get("received") is True, "missing submission receipt")
        check(store.events(completed)[-1]["type"] == "ended", "missing terminal event")
        check(store.events(interrupted) == [], "run crossover")
    snapshot = store.events(completed)
    replay = Store(db)
    check(replay.get_run(completed)["status"] == "completed" and replay.events(completed) == snapshot, "replay changed")
    async with adapter(interrupted, db) as client:
        await call_and_check(client, store, interrupted, "read_current", {})
        await call_and_check(client, store, interrupted, "list_history", {})
    check(replay.get_run(interrupted)["status"] == "interrupted", "disconnected adapter left run active")
    check(replay.events(interrupted)[-1]["type"] == "interrupted", "disconnect not journaled")
    check(replay.events(completed, after=2) == snapshot[2:], "cursor did not resume")
    async with adapter(immediate, db) as client:
        early = await call_and_check(client, store, immediate, "submit_answer", {"choice": "abstain"})
        check(early.get("received") is True, "immediate decision was not accepted")
    check([event["type"] for event in replay.events(immediate)] == ["connected","call_started","call_returned","ended"],
          "immediate decision acquired an unrequested tool step")
    return len(snapshot), len(replay.events(interrupted)), len(replay.events(immediate))


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        try:
            counts = asyncio.run(verify(Path(folder) / "audit.sqlite3"))
        except BaseException as exc:
            # SDK exceptions may contain returned fields; print only the static failure reason.
            raise SystemExit("Live protocol check failed: " + (safe_failure(exc) or type(exc).__name__)) from None
        print("Live stdio and replay passed. Completed/interrupted/immediate event counts:", *counts)
