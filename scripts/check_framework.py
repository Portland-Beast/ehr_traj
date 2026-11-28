"""Check the benchmark's local contracts and any synthetic case/reference pairs."""

import json
import sys
from datetime import datetime
from pathlib import Path
from unicodedata import normalize

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError, ValidationError


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from guidance.pe_wells import REGISTRY, evaluate


def instant(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: {exc}") from exc


def load_artifacts(folder, kind):
    schema = read_json(folder / f"{kind}.schema.json")
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    artifacts = {}
    for path in sorted(folder.glob(f"*.{kind}.json")):
        artifact = read_json(path)
        try:
            validator.validate(artifact)
        except ValidationError as exc:
            raise ValueError(f"{path.name} {exc.json_path}: {exc.message}") from exc
        case_id = artifact["case_id"]
        if case_id in artifacts:
            raise ValueError(f"{path.name}: duplicate {kind} for {case_id}")
        artifacts[case_id] = artifact
    return artifacts


def check_links(case, reference, passages):
    visits = [visit["visit_id"] for visit in case["visits"]]
    if len(visits) != len(set(visits)) or case["target_visit_id"] not in visits:
        raise ValueError("target visit is missing or visit IDs are not unique")
    cutoff = instant(reference["target_order_at"])
    target = next(v for v in case["visits"] if v["visit_id"] == case["target_visit_id"])
    start = instant(target["start_at"])
    if cutoff <= start or ("end_at" in target and cutoff > instant(target["end_at"])):
        raise ValueError("decision boundary outside target encounter")
    orders = reference["study_orders"]
    private_ids = {order["order_id"] for order in orders}
    if len(private_ids) != len(orders):
        raise ValueError("duplicate private order ID")
    first_time = min(instant(order["ordered_at"]) for order in orders)
    earliest = [o for o in orders if instant(o["ordered_at"]) == first_time]
    if len(earliest) != 1 or earliest[0]["order_id"] != reference["target_order_locator"] or first_time != cutoff:
        raise ValueError("cutoff does not match first private target order")
    visible, prior, control, ids = set(), set(), set(), set()
    for v in case["visits"]:
        is_prior = v is not target
        if is_prior and ("end_at" not in v or instant(v["end_at"]) > start):
            raise ValueError("prior visit must end before the target encounter")
        alternate = v.get("control_records", [])
        if alternate and not is_prior:
            raise ValueError("irrelevant-history bank belongs to a prior visit")
        if is_prior:
            def footprint(records):
                return sorted((instant(r["event_at"]), instant(r["available_at"]),
                               len(normalize("NFC", r["text"]))) for r in records)
            if footprint(v["records"]) != footprint(alternate):
                raise ValueError("prior visit and same-patient control differ in record count, timing or text length")
        for kind, records in (("baseline", v["records"]), ("control", alternate)):
            for row in records:
                key = row["evidence_id"]
                if row["source_locator"] in private_ids or key in private_ids:
                    raise ValueError("EHR record points to a private target order")
                if key in ids:
                    raise ValueError("evidence IDs are not unique")
                ids.add(key)
                if is_prior and instant(row["available_at"]) >= start:
                    raise ValueError("history not yet available at encounter start")
                if instant(row["event_at"]) > instant(row["available_at"]):
                    raise ValueError("record available before it occurred")
                if instant(row["event_at"]) < instant(v["start_at"]) or (
                        "end_at" in v and instant(row["event_at"]) > instant(v["end_at"])):
                    raise ValueError("event outside its source visit")
                if kind == "control":
                    control.add(key)
                elif instant(row["available_at"]) < cutoff:
                    visible.add(key)
                    if is_prior:
                        prior.add(key)
    decisive = set(reference["decisive_history_ids"])
    irrelevant = set(reference["irrelevant_history_ids"])
    if not decisive <= prior or irrelevant != control:
        raise ValueError("invalid historical evidence assignment")
    statuses = {}
    for key, item in reference["wells_items"].items():
        if not item["evidence_ids"] or set(item["evidence_ids"]) - visible:
            raise ValueError(f"{key}: missing, hidden or post-cutoff reference evidence")
        if item["points"] not in (0, REGISTRY["criteria"][key]["points"]):
            raise ValueError(f"{key}: incorrect item weight")
        statuses[key] = "yes" if item["points"] else "no"
    rule = evaluate(statuses, ctpa_eligible="yes", in_population="yes")
    if (rule["wells_score"] != reference["wells_total"] or rule["choice"] != reference["reference_test"]
            or set(rule["guideline_ids"]) != set(reference["guideline_ids"])):
        raise ValueError("reference decision, total or citation disagrees with the guidance")
    def crosses_threshold(hidden):
        masked = {name: ("unknown" if set(item["evidence_ids"]) <= hidden else statuses[name])
                  for name, item in reference["wells_items"].items()}
        branch = evaluate(masked, ctpa_eligible="yes", in_population="yes")
        interval = branch.get("score_range")
        return bool(interval and interval[0] <= REGISTRY["threshold"] < interval[1])
    justified = {key for item in reference["wells_items"].values() for key in item["evidence_ids"]}
    if decisive - justified or crosses_threshold(prior) != bool(decisive) or (decisive and not crosses_threshold(decisive)):
        raise ValueError("declared decisive history does not explain the threshold crossing")
    unknown = set(reference["guideline_ids"]).difference(passages)
    if unknown:
        raise ValueError(f"unknown guideline IDs: {sorted(unknown)}")


def main():
    tools = read_json(ROOT / "ehr_mcp/tools.json")["tools"]
    names = [tool["name"] for tool in tools]
    if not names or len(set(names)) != len(names):
        raise ValueError("tool catalog is empty or contains duplicate names")
    for tool in tools:
        Draft202012Validator.check_schema(tool["inputSchema"])
    passages = read_json(ROOT / "guidance/ng158.json")["passages"]
    cases = load_artifacts(ROOT / "cases/synthetic", "case")
    references = load_artifacts(ROOT / "cases/reference", "reference")
    unpaired = cases.keys() ^ references.keys()
    if unpaired:
        raise ValueError(f"case/reference partner missing: {sorted(unpaired)}")
    for case_id, case in cases.items():
        try:
            check_links(case, references[case_id], passages)
        except ValueError as exc:
            raise ValueError(f"{case_id}: {exc}") from exc
    if {r["reference_test"] for r in references.values()} != {"direct_ctpa", "d_dimer_first"}:
        raise ValueError("checkpoint requires synthetic cases for both pathways")
    def prior_vte_crosses(r):
        prior_vte = r["wells_items"]["prior_dvt_or_pe"]
        return (prior_vte["points"] == 1.5 and set(prior_vte["evidence_ids"]) <= set(r["decisive_history_ids"])
                and r["wells_total"] - 1.5 <= REGISTRY["threshold"] < r["wells_total"])
    if not any(prior_vte_crosses(r) for r in references.values()):
        raise ValueError("checkpoint requires a case where confirmed prior DVT/PE crosses the threshold")
    print(f"工具接口 {len(tools)} 项：{', '.join(names)}")
    print(f"指南段落 {len(passages)} 处，病例与参考答案格式已检查，合成病例配对 {len(cases)} 组。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, SchemaError) as exc:
        sys.exit(str(exc))
