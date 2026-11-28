"""Write the two technical screening opinions and their reconciled conclusion."""

import csv
import json
from screen_candidates import OUT, ROOT, STRATA


def read_reviews(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        records = list(csv.DictReader(f))
    result = {row["candidate_id"]: row for row in records}
    if len(result) != len(records):
        raise ValueError("Duplicate candidate in independent review")
    return result


def screen_row(r, round_name, reviewer):
    by_topic = {}
    for e in r["evidence"]:
        by_topic.setdefault(e["topic"], []).append(e["ref"])
    intent_refs = by_topic.get("检查意图", []) + by_topic.get("D-dimer 用途", [])
    return dict(candidate_id=r["candidate_id"], patient_key=r["patient_key"], visit_key=r["visit_key"],
                candidate_pathway=r["entry"], review_round=round_name, reviewer_id=reviewer,
                suspected_pe_indication=r["intent"], indication_source=" / ".join(dict.fromkeys(intent_refs)) or r["anchor_ref"],
                ctpa_eligible=r["eligibility"], first_target_order_at=r["cutoff"] or "",
                order_source=" / ".join(by_topic.get("具名医嘱",[]) + by_topic.get("医嘱候查",[])),
                preorder_wells_evidence_by_item=r["wells"], prior_vte_status=r["history"],
                prior_vte_source=" / ".join(by_topic.get("既往 DVT/PE",[])), guideline_applicability="待人工复核",
                disposition=r["decision"], exclusion_reason=r["reason"], disagreement_and_resolution="")


def main():
    initial = json.loads((OUT / "initial-screening.json").read_text())["records"]
    initial = {r["candidate_id"]: r for r in initial}
    current = json.loads((OUT / "screening.json").read_text())["records"]
    other = read_reviews(OUT / "independent_review.csv")
    ids = {r["candidate_id"] for r in current}
    if ids != other.keys() or ids != initial.keys() or len(ids) != len(current):
        raise ValueError("Candidate lists do not match")
    rounds = []
    for r in current:
        cid = r["candidate_id"]
        a, b = initial[cid], other[cid]
        if (a["patient_key"],a["visit_key"]) != (r["patient_key"],r["visit_key"]):
            raise ValueError(f"{cid}: the sampled encounter changed")
        if (b["independent_group"],b["independent_disposition"]) != (r["entry"],r["decision"]):
            raise ValueError(f"{cid}: resolve the disagreement against the sources before producing a consensus row")
        first = screen_row(a,"independent","初筛规则与核查 A")
        second = dict(candidate_id=cid,patient_key=r["patient_key"],visit_key=r["visit_key"],
                      candidate_pathway=b["independent_group"],review_round="independent",reviewer_id="独立技术审核 B",
                      suspected_pe_indication=b["rationale"],indication_source=b["source_ref"],
                      disposition=b["independent_disposition"],exclusion_reason=b["rationale"],
                      disagreement_and_resolution=b["manual_query"])
        final = screen_row(r,"consensus","技术复核汇总")
        same = (first["candidate_pathway"],first["disposition"]) == (second["candidate_pathway"],second["disposition"])
        clarification = ("排除限本次检得的主动脉靶向检查。" if r["entry"] == STRATA[2] else
                         "观察锚点不能确证首次目标医嘱，保留人工复核。")
        final["disagreement_and_resolution"] = ("入口与处置一致。" if same else "对照原始记录后修订初筛。")+clarification
        rounds.extend([first,second,final])
    with (ROOT/"screening/review_template.csv").open() as template:
        columns = next(csv.reader(template))
    with (OUT/"review_rounds.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=columns)
        writer.writeheader()
        writer.writerows(rounds)
    print(f"{len(current)} screened encounters, {len(rounds)} technical review rows.")


if __name__ == "__main__":
    main()
