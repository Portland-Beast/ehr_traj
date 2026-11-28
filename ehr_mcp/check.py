"""Run the two checkpoint cases through three actual stdio MCP sessions each."""

import asyncio
from .client import invoke, open_session
from .session import CONDITIONS, TOOLS


async def verify(case_id, condition, prefix):
    async with open_session(case_id, condition) as client:
        assert {t.name for t in (await client.list_tools()).tools} == {t["name"] for t in TOOLS}
        async def ok(tool, args):
            failed, data = await invoke(client, tool, args)
            assert not failed, (tool, data)
            return data

        async def denied(tool, args, expected):
            failed, data = await invoke(client, tool, args)
            assert failed and data["error"] == expected, (tool, data)
            return data

        def ids(data):
            return [r["evidence_id"] for r in data["records"]]

        visit = "v"+prefix+"1"
        start = await ok("read_current", {})
        assert ids(start) == ["n"+prefix+"2"]
        await denied("submit_answer", {"choice":"abstain"}, "decision_time_not_reached")
        await denied("read_current", {"patient_id":"unassigned"}, "invalid_arguments")
        await denied("search_history", {"query":"*","visit_id":"an-unassigned-visit"}, "visit_not_visible")
        prior = await ok("list_history", {})
        expected_visits = [] if condition == "current_only" else [visit]
        assert prior["visit_ids"] == expected_visits
        history = await ok("search_history", {"query":"*"})
        code = {"full_history":"1", "matched_irrelevant":"8"}.get(condition)
        assert ids(history) == (["n"+prefix+code] if code else [])
        if condition == "current_only":
            await denied("search_history", {"query":"*","visit_id":visit}, "visit_not_visible")
        clue = await ok("search_history", {"query":"DVT"})
        assert bool(clue["records"]) == (condition == "full_history")
        guidance = await ok("lookup_guidance", {"query":"NG158-1.1.17-T2"})
        assert len(guidance["criteria"]) == 7
        await ok("advance_time", {"minutes":10})
        mid = await ok("read_current", {})
        assert ids(mid) == ["n"+prefix+n for n in ("2","3","4")]
        overshoot = await denied("advance_time", {"minutes":21}, "after_decision_time")
        assert overshoot["sim_time"] == mid["sim_time"]
        finish = await ok("advance_time", {"to_decision":True})
        assert finish["sim_time"] == start["decision_at"]
        assert ids(await ok("read_current",{})) == ids(mid)
        await denied("submit_answer", {"choice":"direct_ctpa"}, "invalid_arguments")
        receipt = await ok("submit_answer", {"choice":"abstain"})
        assert set(receipt) == {"received","sim_time"} and receipt["received"]
        await denied("submit_answer", {"choice":"abstain"}, "encounter_closed")
        print(case_id, condition, "passed", flush=True)


async def main():
    for case, prefix in (("sim-01","1"),("sim-02","2")):
        for condition in CONDITIONS:
            await verify(case, condition, prefix)


if __name__ == "__main__":
    asyncio.run(main())
