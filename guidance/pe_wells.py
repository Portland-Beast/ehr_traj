"""Offline NICE NG158 passage lookup and reference-side rule calculation."""

import argparse
import json
import re
from pathlib import Path


REGISTRY = json.loads(Path(__file__).with_name("ng158.json").read_text(encoding="utf-8"))
TABLE, IMAGING, D_DIMER = "NG158-1.1.17-T2", "NG158-1.1.18", "NG158-1.1.21"


def lookup(query):
    text = query.strip().casefold()
    found = []
    numbers = re.findall(r"(?<![\d.])\d+\.\d+\.\d+(?![\d.])", text)
    if numbers:
        found = [key for key in REGISTRY["passages"] if key.split("-")[1] in numbers]
    elif text:
        terms = {
            TABLE: ("wells", "table 2", "表 2", "评分", "条目", "分值", "dvt", "病史", "心率", "既往",
                    "tachycardia", "surgery", "swell", "haemoptysis", "hemoptysis", "malignancy"),
            IMAGING: ("ctpa", "imaging", "contrast", "renal", "radiation", "v/q", "spect", "planar", "影像", "造影", "过敏", "替代", "肾", "例外", "平面显像"),
            D_DIMER: ("d-dimer", "d dimer", "dimer", "二聚体"),
        }
        if re.search(r"下一项|下一步|next test|适用|肺栓塞|pulmonary embol|\bpe\b|ng158|threshold|阈值",text):
            found = list(REGISTRY["passages"])
        else:
            found = [key for key, words in terms.items() if any(w in text for w in words)]
        if not found and any(text in v["definition"] or text in k for k,v in REGISTRY["criteria"].items()):
            found = [TABLE]
    return {"edition": REGISTRY["edition"], "skill_version": REGISTRY["skill_version"],
            "url": REGISTRY["url"], "scope": REGISTRY["scope"],
            "passages": [{"id": key, "text": REGISTRY["passages"][key]} for key in found],
            "criteria": REGISTRY["criteria"] if TABLE in found else {}}


def score_bounds(states):
    weights = REGISTRY["criteria"]
    if set(states) != set(weights) or any(v not in ("yes","no","unknown") for v in states.values()):
        raise ValueError("Supply yes/no/unknown for all seven Wells items")
    low = sum(weights[k]["points"] for k,v in states.items() if v == "yes")
    high = low + sum(weights[k]["points"] for k,v in states.items() if v == "unknown")
    return [low, high]


def evaluate(states, *, ctpa_eligible, in_population):
    """Evaluate item statuses for rule QA. All population flags and items are explicit."""
    low, high = score_bounds(states)
    if any(v not in ("yes","no","unknown") for v in (ctpa_eligible, in_population)):
        raise ValueError("Use yes/no/unknown for both eligibility flags")
    if in_population != "yes" or ctpa_eligible != "yes":
        return {"choice": "abstain", "wells_score": None, "reason": "applicability_unconfirmed_or_out_of_scope"}
    if low <= REGISTRY["threshold"] < high:
        return {"choice": "abstain", "wells_score": None, "score_range": [low,high], "reason": "incomplete_score"}
    imaging = low > REGISTRY["threshold"]
    return {"choice": "direct_ctpa" if imaging else "d_dimer_first", "wells_score": low if low == high else None, "score_range": [low, high],
            "guideline_ids": [TABLE, IMAGING if imaging else D_DIMER]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["lookup"])
    parser.add_argument("query")
    args = parser.parse_args()
    print(json.dumps(lookup(args.query), ensure_ascii=False, indent=2))
