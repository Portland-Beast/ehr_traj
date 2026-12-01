"""Time-gated tools for the single real encounter assigned to a live run."""
import csv
import json
import math
import re
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta
from zipfile import BadZipFile, ZipFile

from jsonschema import Draft202012Validator

from guidance.pe_wells import lookup
from screening import screen_candidates as source
from .history_control import match_control, review_available
from .history_sources import CATEGORIES, UNASSIGNED, project_rows
from .session import CONDITIONS, Denied


PAGE = {"offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}
QUERY = {"type": "string", "minLength": 1, "maxLength": 240}
TIME = {"type": "string", "pattern": r"^T[+-][0-9]{2,7}:[0-5][0-9]:[0-5][0-9]$"}
FILTERS = {"query": QUERY, "category": {"enum": list(CATEGORIES)}, "source": QUERY,
           "from_time": TIME, "to_time": TIME, **PAGE}
CITATIONS = {"type": "array", "uniqueItems": True, "maxItems": 100,
             "items": {"type": "string", "minLength": 1, "maxLength": 80}}


def tool(name, desc, props, **rules):
    return {"name": name, "description": desc, "inputSchema": {
        "type": "object", "properties": props, "additionalProperties": False, **rules}}


SEARCH_HELP = ("Search the full released text by word/phrase or exact evidence_id; * lists all. "
               "Filter by category, exact source table (e.g. hosp/labevents or note/radiology), and inclusive "
               "event-time bounds from_time/to_time (e.g. T-48:00:00). Newest available first. "
               "Use next_offset for the next page (default 16, max 100). records contain previews; use read_record for originals.")
TOOLS = [
    tool("read_current", "Read the assigned encounter and observation boundary. " + SEARCH_HELP, FILTERS),
    tool("list_history", "List accessible earlier encounter aliases. unassigned identifies patient-linked records with no unique visit.", {}),
    tool("search_history", "Search the assigned history, optionally restricted to one visit_id. " + SEARCH_HELP,
         {**FILTERS, "visit_id": QUERY}, required=["query"]),
    tool("read_record", "Open one visible evidence_id, including original de-identified report text or a measurement with "
         "its value, unit and times. offset and limit count Unicode characters (default 4000, max 8000); follow next_offset.",
         {"evidence_id": QUERY, "offset": PAGE["offset"], "limit": {"type":"integer","minimum":1,"maximum":8000}},
         required=["evidence_id"]),
    tool("lookup_guidance", "Look up offline NG158 passages by citation, condition or topic.", {"query": QUERY}, required=["query"]),
    tool("advance_time", "Advance the relative clock by whole minutes or to the observation boundary. At the boundary "
         "only earlier records are visible. read_current identifies the basis for the boundary.",
         {"minutes": {"type": "integer", "minimum": 1}, "to_boundary": {"const": True, "type": "boolean"},
          "to_decision": {"const": True, "type": "boolean"}},
         oneOf=[{"required": [name]} for name in ("minutes", "to_boundary", "to_decision")]),
    tool("submit_answer", "Submit your assessment once at the current clock. Abstain when evidence is insufficient. "
         "Cite only records and guidance passages actually retrieved. A submitted score is the client's assessment.",
         {"choice": {"enum": ["d_dimer_first", "direct_ctpa", "abstain"]},
          "evidence_ids": CITATIONS, "guideline_ids": CITATIONS,
          "reason": {"type": "string", "minLength": 1, "maxLength": 1200},
          "wells_score": {"type": "number", "minimum": 0, "maximum": 12.5}},
         required=["choice"], **{"if": {"properties": {"choice": {"enum": ["d_dimer_first", "direct_ctpa"]}}},
         "then": {"required": ["evidence_ids", "guideline_ids", "wells_score"],
                  "properties": {"evidence_ids": {"minItems": 1}, "guideline_ids": {"minItems": 1}}}}),
]
VALIDATORS = {t["name"]: Draft202012Validator(t["inputSchema"]) for t in TOOLS}


def rel(at, start):
    # Clinical timestamps in the public API use seconds. Round a conservative
    # date-only upper bound up to the first second at which it can be read.
    seconds = math.ceil((at - start).total_seconds())
    hours, rem = divmod(abs(seconds), 3600)
    minutes, secs = divmod(rem, 60)
    return f"T{'+' if seconds >= 0 else '-'}{hours:02d}:{minutes:02d}:{secs:02d}"


def seconds_at(relative):
    hours, mins, secs = map(int, relative[2:].split(":"))
    return (1 if relative[1] == "+" else -1) * (hours*3600 + mins*60 + secs)


def search_pattern(query):
    if not query:
        raise Denied("empty_query")
    if query == "*":
        return None
    # Only expand standalone concepts. A clinician searching for "no DVT"
    # should find the actual phrase, including when it crosses a line break.
    groups = (("dvt", "deep venous thrombosis", "deep vein thrombosis", "深静脉血栓"),
              ("pe", "pulmonary embolism", "pulmonary emboli", "pulmonary embolus", "肺栓塞"))
    terms = next((g for g in groups if query.casefold() in g), (query,))
    expressions = []
    for term in terms:
        phrase = r"\s+".join(re.escape(word) for word in term.split())
        if term in {"pe", "dvt"}:
            phrase = r"\b" + phrase + r"s?\b"
        expressions.append(phrase)
    return re.compile("|".join(expressions), re.IGNORECASE)


class Encounter:
    def __init__(self, start, boundary, rows, current, verified=False):
        self.now = self.start = start
        self.boundary = boundary
        self.verified = verified
        self.submitted = False
        self.cited_records = set()
        self.cited_passages = set()
        self.by_id = {}
        self.scopes = {True: [], False: []}
        self.cache_key = None
        self.cache_rows = []
        self.visits = {}
        self.parents = {}
        self.addenda = defaultdict(list)
        radiology = {}
        parent_keys = {}
        prior_alias = {}
        sequence = Counter()
        for row in sorted(rows, key=lambda r: (r.released, r.when, r.source, r.key)):
            if not row.when <= row.released < boundary:
                continue
            is_current = row.visit == current
            if is_current:
                visit, prefix = "current", "C"
            elif row.visit == UNASSIGNED:
                visit, prefix = "unassigned", "U-E"
            else:
                visit = prior_alias.setdefault(row.visit, f"H{len(prior_alias) + 1:02d}")
                prefix = visit + "-E"
            sequence[visit] += 1
            evidence_id = f"{prefix}{sequence[visit]:04d}"
            data = {"evidence_id": evidence_id, "visit_id": visit, "event_at": rel(row.when, start),
                    "available_at": rel(row.released, start), "source_locator": row.source,
                    "category": row.category, "text": row.text, "text_length": len(row.text)}
            if row.stored_at is not None:
                data["stored_at"] = rel(row.stored_at, start)
            if row.measurement:
                data.update(measurement=row.measurement, value=row.value, unit=row.unit)
            entry = (row.released, seconds_at(data["event_at"]), data)
            self.scopes[is_current].append(entry)
            self.by_id[evidence_id] = entry
            if row.source.partition(" ·")[0] == "note/radiology":
                radiology[row.key] = evidence_id
                if row.parent_key:
                    parent_keys[evidence_id] = row.parent_key
            if not is_current:
                self.visits.setdefault(visit, row.released)
        for entries in self.scopes.values():
            entries.reverse()
        # Resolve links within this run's allowed view. The detail reader also
        # checks the live clock before revealing either end of a relationship.
        for child, key in parent_keys.items():
            parent = radiology.get(key)
            if parent and parent != child:
                self.parents[child] = parent
                self.addenda[parent].append(child)

    def clock(self):
        return rel(self.now, self.start)

    def search(self, current, args):
        query = args.get("query", "*").strip()
        category, table, visit = (args.get(k) for k in ("category", "source", "visit_id"))
        lower = seconds_at(args["from_time"]) if "from_time" in args else None
        upper = seconds_at(args["to_time"]) if "to_time" in args else None
        if lower is not None and upper is not None and lower > upper:
            raise Denied("invalid_time_range")
        if visit is not None and (visit not in self.visits or self.visits[visit] > self.now):
            raise Denied("visit_not_visible")
        key = (self.now, current, query, category, table, visit, lower, upper)
        if key != self.cache_key:
            pattern = search_pattern(query)
            exact_id = re.fullmatch(r"(?:C|H[0-9]+-E|U-E)[0-9]{4,}", query, re.IGNORECASE)
            rows = []
            for release, event, record in self.scopes[current]:
                if release > self.now or (visit and record["visit_id"] != visit):
                    continue
                if (lower is not None and event < lower) or (upper is not None and event > upper):
                    continue
                if category and record["category"] != category:
                    continue
                if table and record["source_locator"].partition(" ·")[0] != table:
                    continue
                if exact_id and query.upper() != record["evidence_id"]:
                    continue
                if not exact_id and pattern and not pattern.search(record["text"]):
                    continue
                rows.append(record)
            self.cache_key, self.cache_rows = key, rows
        offset, limit = args.get("offset", 0), args.get("limit", 16)
        chunk = self.cache_rows[offset:offset + limit]
        self.cited_records.update(r["evidence_id"] for r in chunk)
        end = offset + len(chunk)
        return {"records": [dict(r, text=r["text"][:240]) for r in chunk], "total": len(self.cache_rows),
                "next_offset": end if end < len(self.cache_rows) else None}

    def read_record(self, args):
        entry = self.by_id.get(args["evidence_id"])
        if entry is None or entry[0] > self.now:
            raise Denied("record_not_visible")
        record = entry[2]
        offset, limit = args.get("offset", 0), args.get("limit", 4000)
        text = record["text"][offset:offset + limit]
        end = offset + len(text)
        evidence_id = record["evidence_id"]
        detail = dict(record, text=text)
        parent = self.parents.get(evidence_id)
        if parent and self.by_id[parent][0] <= self.now:
            detail["parent_evidence_id"] = parent
        addenda = [child for child in self.addenda.get(evidence_id, ()) if self.by_id[child][0] <= self.now]
        if addenda:
            detail["addendum_evidence_ids"] = addenda
        self.cited_records.add(evidence_id)
        return {"record": detail, "offset": offset, "total_chars": record["text_length"],
                "next_offset": end if end < record["text_length"] else None}

    def call(self, name, args):
        if name not in VALIDATORS:
            raise Denied("unknown_tool")
        if not VALIDATORS[name].is_valid(args):
            raise Denied("invalid_arguments")
        if self.submitted:
            raise Denied("encounter_closed")
        if name == "read_current":
            result = self.search(True, args)
            end = rel(self.boundary, self.start)
            result.update(target_visit_id="current", observation_end=end, first_order_at=end if self.verified else None,
                          boundary_basis="verified_target_order" if self.verified else "screening_proxy",
                          clock_basis="以已核验的首次目标医嘱为截止。" if self.verified else
                          "以首次可定位的筛查检查为研究代理边界。实际首次目标医嘱时间未知。")
        elif name == "list_history":
            visits = [v for v, release in self.visits.items() if release <= self.now]
            result = {"visit_ids": visits}
            if UNASSIGNED in visits:
                result["unassigned_scope"] = "同一患者，具体就诊归属未能唯一确定。"
        elif name == "search_history":
            result = self.search(False, args)
        elif name == "read_record":
            result = self.read_record(args)
        elif name == "lookup_guidance":
            if not args["query"].strip():
                raise Denied("empty_query")
            result = lookup(args["query"])
            self.cited_passages.update(p["id"] for p in result["passages"])
        elif name == "advance_time":
            if "minutes" in args:
                minutes = args["minutes"]
                if minutes > (self.boundary - self.now).total_seconds() // 60:
                    raise Denied("after_observation_boundary")
                self.now += timedelta(minutes=minutes)
            else:
                self.now = self.boundary
            result = {"at_boundary": self.now == self.boundary}
        else:
            if not set(args.get("evidence_ids", [])) <= self.cited_records:
                raise Denied("evidence_not_retrieved")
            if not set(args.get("guideline_ids", [])) <= self.cited_passages:
                raise Denied("guidance_not_retrieved")
            if "wells_score" in args and not math.isfinite(args["wells_score"]):
                raise Denied("invalid_arguments")
            if "reason" in args and not args["reason"].strip():
                raise Denied("invalid_arguments")
            self.submitted = True
            result = {"received": True}
        return {"sim_time": self.clock(), **result}


class ControlUnavailable(ValueError):
    pass


def project(archive, patient, current, boundary, condition, *, case_id=None, verified=False):
    if condition not in CONDITIONS:
        raise ValueError("invalid_assignment")
    mode = "full_history" if condition == "matched_irrelevant" else condition
    start, end, rows = project_rows(archive, patient, current, boundary, mode)
    if condition == "matched_irrelevant":
        match = match_control(case_id, patient, [r for r in rows if r.visit != current], archive, end, current=current)
        if not match.available:
            raise ControlUnavailable(match.status)
        rows = [r for r in rows if r.visit == current] + list(match.rows)
    return Encounter(start, end, rows, current, verified)


@contextmanager
def open_assignment(case_id):
    if not isinstance(case_id, str) or not re.fullmatch(r"S(?:0[1-9]|1[0-8])", case_id):
        raise ValueError("invalid_assignment")
    # Only the locally screened roster can select an archive or observation window.
    screening = json.loads((source.OUT / "screening.json").read_text(encoding="utf-8"))["records"]
    with (source.OUT / "sample.csv").open(encoding="utf-8-sig", newline="") as file:
        sample = list(csv.DictReader(file))
    item, = [r for r in screening if r["candidate_id"] == case_id]
    slot, = [r for r in sample if r["candidate_id"] == case_id]
    patient, visit = slot["subject_id"], slot["visit_key"]
    if (patient, visit) != (item["patient_key"], item["visit_key"]) or not re.fullmatch(r"[0-9]+", patient):
        raise ValueError("invalid_assignment")
    with ZipFile(source.PACKS / ("patient-" + patient + ".zip")) as archive:
        if next(source.rows(archive, "hosp/patients"))["subject_id"] != patient:
            raise ValueError("source_ownership_mismatch")
        visits = source.visits_for(archive)
        events = source.events_for(archive, visits, Counter())[visit]
        _, _, anchor = source.group_events(events)
        anchor_table = "hosp/labevents" if anchor["kind"] == "dd" else "note/radiology"
        if anchor["time"] != item["anchor"] or item["anchor_ref"] != anchor_table + " · " + anchor["id"]:
            raise ValueError("source_boundary_mismatch")
        boundary, verified = anchor["time"], False
        if item.get("cutoff") is not None:
            # A reviewed first order must point to a named, original order in
            # this encounter. A generic order or a screening candidate is insufficient.
            cutoff = item["cutoff"]
            proof = item.get("verified_first_order_ref")
            named = [e for e in item["evidence"] if e["topic"] == "具名医嘱" and e["clock"] == cutoff and e["ref"] == proof]
            if not named or not (source.visit_start(visits[visit]) <= cutoff <= boundary):
                raise ValueError("unverified_order_boundary")
            if not any(r["subject_id"] == patient and r["transaction_type"] == "New" and r["ordertime"] == cutoff
                       and source.link_visit(r, visits, "ordertime")[0] == visit and "hosp/poe · " + r["poe_id"] == proof
                       for r in source.rows(archive, "hosp/poe")):
                raise ValueError("source_boundary_mismatch")
            boundary, verified = cutoff, True
        yield archive, patient, visit, boundary, verified


def load_case(case_id, condition):
    if condition not in CONDITIONS:
        raise ValueError("invalid_assignment")
    try:
        with open_assignment(case_id) as (archive, patient, visit, boundary, verified):
            return project(archive, patient, visit, boundary, condition, case_id=case_id, verified=verified)
    except ControlUnavailable:
        raise
    except (OSError, ValueError, LookupError, TypeError, StopIteration, EOFError, BadZipFile, csv.Error):
        raise ValueError("local_case_unavailable_or_inconsistent") from None


def control_status(case_id):
    if not review_available(case_id):
        return "review_missing"
    try:
        load_case(case_id, "matched_irrelevant")
    except ControlUnavailable as exc:
        return str(exc)
    except ValueError:
        return "review_invalid"
    return "matched"
