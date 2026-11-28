"""Produce offline scripted replays using actual tool responses on synthetic cases."""

import asyncio
import json
from pathlib import Path

from ehr_mcp.client import invoke, open_session
from ehr_mcp.session import CONDITIONS
from guidance.pe_wells import D_DIMER, IMAGING, TABLE


async def record(case, condition):
    events = []
    async with open_session(case, condition) as client:
        async def step(tool, args, expected_error=None):
            failed, result = await invoke(client, tool, args)
            if failed != (expected_error is not None) or result.get("error") != expected_error:
                raise ValueError(f"Unexpected scripted response to {tool}")
            events.append({"sequence":len(events)+1, "sim_time":result["sim_time"], "tool":tool,
                           "arguments":args, "status":"denied" if failed else "ok",
                           "evidence_ids":[r["evidence_id"] for r in result.get("records",[])],
                           "result":result})
            return result

        await step("read_current", {})
        await step("advance_time", {"minutes":10})
        current = await step("read_current", {})
        await step("list_history", {})
        await step("search_history", {"query":"*"})
        retrieved = await step("search_history", {"query":"DVT"})
        await step("lookup_guidance", {"query":"PE"})
        await step("advance_time", {"minutes":25}, "after_decision_time")
        await step("advance_time", {"to_decision":True})
        # These are authored demonstration responses. There is no model,
        # evaluator or read of a private answer file in this client.
        cited = [r["evidence_id"] for r in current["records"]+retrieved["records"]]
        if case == "sim-01":
            answer = {"choice":"d_dimer_first","wells_score":4,"evidence_ids":cited,"guideline_ids":[TABLE,D_DIMER]}
        elif "n21" in cited:
            answer = {"choice":"direct_ctpa","wells_score":4.5,"evidence_ids":cited,"guideline_ids":[TABLE,IMAGING]}
        else:
            answer = {"choice":"abstain"}
        await step("submit_answer",answer)
    return {"run_id":case+"-"+condition,"case_id":case,"agent":None,
            "history_condition":condition,"origin":"scripted","events":events}


async def main():
    runs = [await record(case, condition) for case in ("sim-01","sim-02") for condition in CONDITIONS]
    output = Path(__file__).with_name("demo-events.js")
    output.write_text("window.EHR_DEMOS = "+json.dumps(runs,ensure_ascii=False,separators=(",",":"))+";\n",encoding="utf-8")
    print(f"{len(runs)} scripted replays, {sum(len(r['events']) for r in runs)} MCP calls")


if __name__ == "__main__":
    asyncio.run(main())
