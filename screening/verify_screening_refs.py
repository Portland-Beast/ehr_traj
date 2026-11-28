"""Verify all concrete primary-screen locators against the original 18 archives."""

import csv
import json
from collections import Counter, defaultdict
from zipfile import ZipFile

from check_independent import HERE, INPUT, SAMPLE, attribute, records, visits


def by_candidate(rows):
    indexed = {}
    for row in rows:
        ident = row["candidate_id"]
        if not ident or ident in indexed:
            raise ValueError("Missing or duplicate candidate ID in audit input")
        indexed[ident] = row
    return indexed


def main():
    if not __debug__:
        raise SystemExit("Run the reference audit with Python assertions enabled (omit -O and PYTHONOPTIMIZE).")
    initial = by_candidate(json.loads((HERE / "screening.json").read_text())["records"])
    with SAMPLE.open(newline="") as f:
        blind = by_candidate(csv.DictReader(f))
    with (HERE / "independent_review.csv").open(newline="") as f:
        independent = by_candidate(csv.DictReader(f))
    controls = by_candidate(json.loads((HERE / "independent_controls.json").read_text()))
    assert initial and initial.keys() == blind.keys() == independent.keys() == controls.keys()
    metrics = Counter()
    crit = {"DVT 体征", "PE 比其他诊断更可能", "咯血", "活动性恶性肿瘤", "近期手术或制动", "心率 >100 次/分", "既往 DVT/PE"}
    for ident, item in initial.items():
        assert (item["patient_key"], item["visit_key"]) == (blind[ident]["subject_id"], blind[ident]["visit_key"])
        assert item["entry"] == independent[ident]["independent_group"]
        assert item["decision"] == independent[ident]["independent_disposition"]
        assert item["order_count"] == controls[ident]["generic"]
        assert controls[ident]["named"] == item["exact_count"] == 0
        assert item["cutoff"] is None
        assert crit <= {e["topic"] for e in item["evidence"]}
        with ZipFile(INPUT / ("patient-"+item["patient_key"]+".zip")) as z:
            ws = visits(z)
            s = min(a for a,b,t in ws[item["visit_key"]])
            assert any(a <= item["anchor"] < b for a, b, _ in ws[item["visit_key"]])
            lookups = defaultdict(dict)
            fields = {"note/radiology":"note_id", "note/discharge":"note_id",
                      "hosp/poe":"poe_id", "hosp/labevents":"labevent_id", "ed/triage":"stay_id"}
            for table, field in fields.items():
                lookups[table] = {r[field]:r for r in records(z,table)}
            anchor_table, anchor_key = item["anchor_ref"].split(" · ", 1)
            assert anchor_table == ("hosp/labevents" if item["entry"] == "D-dimer" else "note/radiology")
            assert anchor_key == controls[ident]["first_source"]
            anchor_row = lookups[anchor_table][anchor_key]
            assert anchor_row["subject_id"] == item["patient_key"]
            assert anchor_row["charttime"] == item["anchor"]
            assert attribute(anchor_row, anchor_row["charttime"], ws)[0] == item["visit_key"]
            lookups["ed/vitalsign"] = {r["stay_id"]+"/"+r["charttime"]:r for r in records(z,"ed/vitalsign")}
            lookups["hosp/diagnoses_icd"] = {r["hadm_id"]+"/"+r["seq_num"]:r for r in records(z,"hosp/diagnoses_icd")}
            lookups["icu/chartevents"] = {r["stay_id"]+"/"+r["itemid"]+"/"+r["charttime"]:r for r in records(z,"icu/chartevents")}
            lookups["hosp/admissions"] = {r["hadm_id"]:r for r in records(z,"hosp/admissions")}
            for e in item["evidence"]:
                if " · " not in e["ref"] or e["ref"].split(" · ")[0] == "目标就诊":
                    continue
                table, pointer = e["ref"].split(" · ",1)
                if table.startswith("note/radiology +"):
                    table = "note/radiology"
                row = lookups[table][pointer]
                assert row["subject_id"] == item["patient_key"]
                if e["topic"]=="既往 DVT/PE":
                    assert e["clock"] < s
                    assert lookups["hosp/admissions"][row["hadm_id"]]["dischtime"] < s
                if e["topic"] in crit | {"CTPA 适用性"} and e["clock"]:
                    assert e["clock"] < item["anchor"]
                if table == "ed/triage":
                    clock = ""  # This table has no observation timestamp.
                elif table == "hosp/poe":
                    clock = row["ordertime"]
                elif table == "hosp/diagnoses_icd":
                    clock = lookups["hosp/admissions"][row["hadm_id"]]["dischtime"]
                elif e["topic"] in {"D-dimer 化验","胸部影像"} or table=="ed/vitalsign":
                    clock = row["charttime"]
                else:
                    clock = row["storetime"]
                assert e["clock"] == clock
                metrics["concrete_references"] += 1
        metrics["encounters"] += 1
    assert len(blind)==len(initial)==len(independent)==metrics["encounters"]
    print(dict(metrics))


if __name__=="__main__":
    main()
