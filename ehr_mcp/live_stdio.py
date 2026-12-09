"""Serve one locally assigned MIMIC run as an MCP server on standard I/O."""
import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp import types
from mcp.server.models import InitializationOptions
from mcp.server.session import ServerSession
from mcp.server.stdio import stdio_server
from mcp.shared.session import RequestResponder

from ehr_mcp.live_session import TOOLS, Denied, load_case
from ehr_mcp.live_store import Store


OPTIONS = InitializationOptions(
    server_name="local-ehr", server_version="2.0", capabilities=types.ServerCapabilities(tools=types.ToolsCapability()),
    instructions=(
        "Investigate the assigned historical encounter using only the available tools. read_current gives "
        "the relative clock, observation_end and boundary_basis. Use advance_time(to_boundary=true) to investigate "
        "everything in the assigned window. read_current and search_history search full released text and list "
        "previews; filter by category, source table and relative event time. Page with next_offset and open "
        "read_record by evidence_id for original de-identified wording, values, units and clinical conclusions. "
        "Read report conclusions in context to distinguish affirmed, negated and uncertain findings. "
        "Records must have been available by the clock and strictly before the boundary. A screening_proxy "
        "is the earliest observable screening test; the actual first target order is unknown. "
        "Use guidance, cite retrieved evidence and submit your assessment or abstain if evidence is insufficient."
    ),
)


def tool_result(payload, failed):
    return types.CallToolResult(structuredContent=payload, isError=failed,
                                content=[types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))])


class Binding:
    def __init__(self, store, run_id):
        self.store = store
        self.run_id = run_id
        assignment = store.get_run(run_id)
        self.session = load_case(assignment["case_id"], assignment["condition"], assignment["time_policy"])
        self.owner = False
        self.terminal = False
        self.attempted = False

    def initialized(self, client_name):
        if self.attempted:
            return
        self.attempted = True
        try:
            self.store.connect(self.run_id, client_name[:120])
        except (ValueError, BlockingIOError):
            return
        self.owner = True

    def close(self):
        if self.owner and not self.terminal:
            self.store.interrupt(self.run_id, "client_disconnected")
            self.terminal = True

    def call(self, name, args):
        if not self.owner:
            return tool_result({"error": "run_not_connected"}, True)
        if self.terminal:
            return tool_result({"sim_time": self.session.clock(), "error": "encounter_closed"}, True)
        try:
            call_id = self.store.start_call(self.run_id, name, args, sim_time=self.session.clock())
        except ValueError:
            return tool_result({"sim_time": self.session.clock(), "error": "run_not_available"}, True)
        failed = False
        internal_failure = False
        try:
            payload = self.session.call(name, args)
        except Denied as exc:
            failed, payload = True, {"sim_time": self.session.clock(), "error": str(exc)}
        except Exception:
            # Do not expose private paths, raw records or exception arguments.
            internal_failure = True
            failed, payload = True, {"sim_time": self.session.clock(), "error": "tool_failed"}
        submitted = name == "submit_answer" and not failed
        try:
            self.store.finish_call(self.run_id, call_id, payload, failed=failed,
                                   sim_time=self.session.clock(), submitted=submitted)
        except Exception:
            self.close()
            return tool_result({"sim_time": self.session.clock(), "error": "journal_unavailable"}, True)
        if submitted:
            self.terminal = True
        elif internal_failure:
            # An unexpected error may have partially mutated the session clock
            # or citation receipts. Preserve the failed call and end this run.
            self.store.interrupt(self.run_id, "tool_failed")
            self.terminal = True
        return tool_result(payload, failed)


async def serve(store, run_id):
    binding = Binding(store, run_id)
    try:
        async with stdio_server() as (reader, writer):
            async with ServerSession(reader, writer, OPTIONS) as session:
                # Consume requests serially so a clock advance, evidence receipt,
                # or submission cannot interleave with a second tool operation.
                async for message in session.incoming_messages:
                    if isinstance(message, types.ClientNotification):
                        if isinstance(message.root, types.InitializedNotification) and session.client_params is not None:
                            binding.initialized(session.client_params.clientInfo.name)
                        continue
                    if not isinstance(message, RequestResponder):
                        continue
                    with message:
                        request = message.request.root
                        if isinstance(request, types.PingRequest):
                            result = types.EmptyResult()
                        elif isinstance(request, types.CallToolRequest):
                            result = binding.call(request.params.name, request.params.arguments or {})
                        elif isinstance(request, types.ListToolsRequest) and binding.owner:
                            result = types.ListToolsResult(tools=[types.Tool(**tool) for tool in TOOLS])
                        else:
                            unavailable = isinstance(request, types.ListToolsRequest)
                            await message.respond(types.ErrorData(code=-32002 if unavailable else types.METHOD_NOT_FOUND,
                                                                  message="run_not_connected" if unavailable else "method_not_found"))
                            continue
                        await message.respond(types.ServerResult(result))
    finally:
        binding.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--db", type=Path, help="local journal path (defaults to the private project journal)")
    args = parser.parse_args()
    if sys.stdout.isatty():
        raise SystemExit("Connect from an MCP client over standard I/O.")
    # The SDK can attach raw malformed client payloads to diagnostics. The
    # journal carries the application-level audit; stderr must stay data-free.
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(serve(Store(args.db), args.run_id))
    except KeyboardInterrupt:
        pass
    except Exception:
        raise SystemExit("Local MCP run unavailable. Verify the local assignment, journal and private source files.") from None


if __name__ == "__main__":
    main()
