"""A single patient/visit/time-bound EHR session. No patient package I/O."""

import json
import re
from datetime import timedelta
from pathlib import Path

from jsonschema import Draft202012Validator

from guidance.pe_wells import lookup
from scripts.check_framework import instant


CONDITIONS = ("full_history", "current_only", "matched_irrelevant")
TOOLS = json.loads(Path(__file__).with_name("tools.json").read_text())["tools"]
VALIDATORS = {t["name"]: Draft202012Validator(t["inputSchema"]) for t in TOOLS}
RECORD_FIELDS = ("evidence_id", "event_at", "available_at", "source_locator", "text")


class Denied(Exception):
    """Stable tool error code. Carries no hidden record or reference material."""


def terms_for(query):
    query = query.strip().casefold()
    if not query:
        raise Denied("empty_query")
    terms = [query]
    for pattern, aliases in (
        (r"\bdvt\b|深静脉血栓|deep (?:vein|venous) thrombosis", ("dvt", "深静脉血栓", "deep vein thrombosis")),
        (r"\bpe\b|肺栓塞|pulmonary embol", ("肺栓塞", "pulmonary embol")),
    ):
        if re.search(pattern, query):
            terms.extend(aliases)
    return terms


class Session:
    def __init__(self, case, condition, cutoff):
        if condition not in CONDITIONS:
            raise ValueError("unknown history condition")
        self.case_id = case["case_id"]
        self.visit_id = case["target_visit_id"]
        self.cutoff = instant(cutoff)
        target = next(v for v in case["visits"] if v["visit_id"] == self.visit_id)
        self.now = instant(target["start_at"])
        self.submission = None
        self.records = []
        for v in case["visits"]:
            current = v["visit_id"] == self.visit_id
            if not current and (condition == "current_only" or not v.get("end_at") or instant(v["end_at"]) > self.now):
                continue
            bank = "control_records" if not current and condition == "matched_irrelevant" else "records"
            for record in v.get(bank, []):
                release = instant(record["available_at"])
                if release < self.cutoff and instant(record["event_at"]) <= release:
                    projected = {key: record[key] for key in RECORD_FIELDS}
                    projected["visit_id"] = v["visit_id"]
                    self.records.append((release, projected))
        self.records.sort(key=lambda item: (item[0], item[1]["evidence_id"]))

    def visible(self, current):
        return [row for available, row in self.records if available <= self.now
                and (row["visit_id"] == self.visit_id) == current]

    def clock(self):
        return self.now.isoformat().replace("+00:00", "Z")

    def call(self, name, arguments):
        if name not in VALIDATORS:
            raise Denied("unknown_tool")
        if not VALIDATORS[name].is_valid(arguments):
            raise Denied("invalid_arguments")
        if self.submission is not None:
            raise Denied("encounter_closed")
        if name == "read_current":
            result = {"records": self.visible(True), "target_visit_id": self.visit_id,
                      "decision_at": self.cutoff.isoformat().replace("+00:00", "Z")}
        elif name == "list_history":
            result = {"visit_ids": list(dict.fromkeys(r["visit_id"] for r in self.visible(False)))}
        elif name == "search_history":
            history = self.visible(False)
            if "visit_id" in arguments:
                history = [r for r in history if r["visit_id"] == arguments["visit_id"]]
                if not history:
                    raise Denied("visit_not_visible")
            terms = terms_for(arguments["query"])
            result = {"records": [r for r in history if terms[0] == "*" or r["evidence_id"].casefold() == terms[0]
                                  or any(term in r["text"].casefold() for term in terms)]}
        elif name == "lookup_guidance":
            if not arguments["query"].strip():
                raise Denied("empty_query")
            result = lookup(arguments["query"])
        elif name == "advance_time":
            if arguments.get("to_decision"):
                self.now = self.cutoff
            else:
                minutes = arguments["minutes"]
                if minutes > (self.cutoff - self.now).total_seconds() / 60:
                    raise Denied("after_decision_time")
                self.now += timedelta(minutes=minutes)
            result = {"at_decision": self.now == self.cutoff}
        elif name == "submit_answer":
            if self.now != self.cutoff:
                raise Denied("decision_time_not_reached")
            self.submission = dict(arguments)
            result = {"received": True}
        else:
            raise Denied("unknown_tool")
        return {"sim_time": self.clock(), **result}
