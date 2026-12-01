"""Verify local MCP visibility and retrieval against the assigned real archives.

Only aggregate status is printed. A failed assertion must not include patient data.
"""
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from screening import screen_candidates as source
from .live_session import TOOLS, Denied, load_case, rel
from .live_stdio import Binding
from .live_store import Store


# These independent oracle tables carry both occurrence time and release time;
# an eligible row is never selected by its clinical name, value, or note topics.
DUAL_CLOCK_TABLES = (
    "hosp/labevents", "hosp/emar", "icu/chartevents", "icu/datetimeevents",
    "icu/outputevents", "note/radiology", "note/discharge",
)
NOTE_TABLES = {"note/discharge", "note/radiology"}
TIMED_ADDITIONAL = {
    "hosp/poe": "ordertime", "hosp/services": "transfertime", "ed/pyxis": "charttime",
    "ed/medrecon": "charttime", "ed/vitalsign": "charttime",
}


def check(value, reason="source or access invariant"):
    if not value:
        raise AssertionError("live MCP check: " + reason)


def reject(session, name, arguments, error=None):
    try:
        session.call(name, arguments)
    except Denied as exc:
        if error is not None:
            check(str(exc) == error, "unexpected rejection code")
    else:
        check(False, "an invisible record or invalid operation was allowed")


def page_all(session, name, arguments, page_size=40):
    entries = []
    count = None
    while True:
        page = session.call(name, dict(arguments, limit=page_size, offset=len(entries)))
        if count is None:
            count = page["total"]
        check(count == page["total"] and len(page["records"]) <= page_size, "unstable pagination")
        entries.extend(page["records"])
        if page["next_offset"] is None:
            check(len(entries) == count and len({r["evidence_id"] for r in entries}) == count,
                  "result pages skipped or repeated evidence")
            return entries
        check(len(entries) == page["next_offset"] and page["records"], "non-advancing cursor")


def read_full(session, entry, size=1021):
    parts = []
    offset = 0
    while True:
        chunk = session.call("read_record", {"evidence_id": entry["evidence_id"], "offset": offset, "limit": size})
        record = chunk["record"]
        for field in ("visit_id", "evidence_id", "event_at", "available_at", "source_locator", "category"):
            check(record[field] == entry[field], "detail belongs to different evidence")
        check(record.get("stored_at") == entry.get("stored_at"), "inconsistent source storage clock")
        check(chunk["total_chars"] == entry["text_length"], "wrong detail length")
        parts.append(record["text"])
        offset += len(parts[-1])
        if chunk["next_offset"] is None:
            check(offset == entry["text_length"], "detail silently truncated")
            return "".join(parts)
        check(len(parts[-1]) == size and chunk["next_offset"] == offset, "overlapping text chunks")


def seconds(clock):
    check(re.fullmatch(r"T[-+]\d+:\d{2}:\d{2}", clock), "invalid relative clinical clock")
    h, m, s = [int(part) for part in clock[2:].split(":")]
    return (-1 if clock[1] == "-" else 1) * (3600*h + 60*m + s)


def table_of(entry):
    return entry["source_locator"].split(" ·", 1)[0]


def oracle(screen):
    # Re-read every row of the raw source tables; this does not call the new
    # projection or its record selection, summarizer, or table adapter.
    clocks = Counter()
    note_rows = defaultdict(list)
    report_links = set()
    urine = Counter()
    blocked = Counter()
    inverted_values = Counter()
    patient, visit = screen["patient_key"], screen["visit_key"]
    cutoff = screen["anchor"]
    with ZipFile(source.PACKS / ("patient-" + patient + ".zip")) as archive:
        visits = source.visits_for(archive)
        start = source.visit_start(visits[visit])
        origin = datetime.fromisoformat(start)
        labels = {r["itemid"]: r for r in source.rows(archive, "hosp/d_labitems")}
        icu_labels = {r["itemid"]: r["label"] for r in source.rows(archive, "icu/d_items")}
        for detail in source.rows(archive, "note/radiology_detail"):
            note, other = detail["note_id"], detail["field_value"]
            if detail["field_name"] == "addendum_note_id":
                report_links.add((note, other))
            elif detail["field_name"] == "parent_note_id":
                report_links.add((other, note))
        for table in DUAL_CLOCK_TABLES:
            for raw in source.rows(archive, table):
                when, released = raw["charttime"], raw["storetime"]
                if not (when and released and max(when, released) < cutoff):
                    if when and when < cutoff and released and released >= cutoff:
                        blocked["delayed"] += 1
                    if when == cutoff or released == cutoff:
                        blocked["tied"] += 1
                    continue
                linked = source.link_visit(raw, visits)[0]
                current = linked == visit
                start_at = rel(datetime.fromisoformat(when), origin)
                visible_at = rel(datetime.fromisoformat(max(when, released)), origin)
                stored_at = rel(datetime.fromisoformat(released), origin) if released < when else None
                if stored_at:
                    blocked["inverted"] += 1
                key = (table, current, start_at, visible_at, stored_at)
                clocks[key] += 1
                value = raw.get("value") or raw.get("valuenum", "")
                if stored_at and table.startswith("icu/") and re.fullmatch(r"-?\d+(?:\.\d+)?", value):
                    inverted_values[(key, icu_labels[raw["itemid"]], value, raw["valueuom"])] += 1
                if table in NOTE_TABLES and raw["text"]:
                    note_rows[key].append((raw["note_id"], raw["note_type"], raw["text"]))
                if table == "hosp/labevents" and current:
                    lab = labels.get(raw["itemid"], {})
                    if lab.get("fluid", "").lower() == "urine":
                        # A chemistry result may have only non-numeric text.
                        urine[(start_at, visible_at, lab["label"], raw["value"] or raw["valuenum"], raw["valueuom"])] += 1
        additional = Counter()
        issued = {}
        for table, column in TIMED_ADDITIONAL.items():
            for raw in source.rows(archive, table):
                if table == "hosp/poe" and raw[column]:
                    issued[(raw["poe_id"], raw["poe_seq"])] = raw[column]
                if raw[column] and raw[column] < cutoff:
                    copies = (sum(bool(raw[k]) for k in ("temperature","heartrate","resprate","o2sat","sbp","dbp","rhythm","pain"))
                              if table == "ed/vitalsign" else 1)
                    at = rel(datetime.fromisoformat(raw[column]), origin)
                    additional[(table, at, at)] += copies
        pharmacy = {}
        for raw in source.rows(archive, "hosp/pharmacy"):
            entered, verified = raw["entertime"], raw["verifiedtime"]
            if not entered:
                continue
            pharmacy[raw["pharmacy_id"]] = entered
            for at in (entered, verified if verified and verified >= entered else None):
                if at and at < cutoff:
                    visible = rel(datetime.fromisoformat(at), origin)
                    additional[("hosp/pharmacy", visible, visible)] += 1
        for raw in source.rows(archive, "hosp/prescriptions"):
            dates = [t for t in (pharmacy.get(raw["pharmacy_id"]), issued.get((raw["poe_id"], raw["poe_seq"]))) if t]
            if dates and max(dates) < cutoff:
                at = rel(datetime.fromisoformat(max(dates)), origin)
                additional[("hosp/prescriptions", at, at)] += 1
        consult = defaultdict(lambda: defaultdict(list))
        for raw in source.rows(archive, "hosp/poe_detail"):
            if raw["field_name"] in {"Consult Status", "Consult Status Time"}:
                consult[(raw["poe_id"], raw["poe_seq"])][raw["field_name"]].append(raw["field_value"])
        for key, details in consult.items():
            states, times = details["Consult Status"], details["Consult Status Time"]
            if len(states) == len(times) == 1 and states[0] and key in issued:
                try:
                    event = datetime.fromisoformat(times[0])
                except ValueError:
                    continue
                release = max(event, datetime.fromisoformat(issued[key]))
                if release < datetime.fromisoformat(cutoff):
                    additional[("hosp/poe_detail", rel(event, origin), rel(release, origin))] += 1
        for table in ("icu/inputevents", "icu/ingredientevents", "icu/procedureevents"):
            for raw in source.rows(archive, table):
                begin, end, stored = raw["starttime"], raw["endtime"], raw["storetime"]
                if not begin or not stored:
                    continue
                milestones = [max(begin, stored)]
                if end and end >= begin:
                    milestones.append(max(end, stored))
                for at in milestones:
                    if at < cutoff:
                        additional[(table, rel(datetime.fromisoformat(begin), origin),
                                    rel(datetime.fromisoformat(at), origin))] += 1
    return clocks, note_rows, urine, blocked, additional, inverted_values, report_links


def normalized(text):
    return " ".join(text.lower().split())


def note_phrases(text):
    # Use three separate contiguous passages from the actual note; omit raw IDs,
    # date fields and numeric strings that the authorized reader deliberately masks.
    candidates = re.findall(r"\b[A-Za-z]{2,}(?:[ \t]+[A-Za-z]{2,}){2,5}\b", text)
    probes = [normalized(candidates[i]) for i in sorted({0, len(candidates)//2, len(candidates)-1})] if candidates else []
    for section in re.finditer(r"\b(?:impression|discharge diagnos(?:is|es)|principal diagnos(?:is|es))\s*:\s*", text, re.I):
        clinical = re.search(r"\b[A-Za-z]{2,}(?:[ \t]+[A-Za-z]{2,}){2,4}\b", text[section.end():section.end()+170])
        if clinical:
            probes.append(normalized(clinical[0]))
    return probes


def verify_report_links(session, pairs, published):
    children = defaultdict(list)
    parents = {}
    for parent, child in pairs:
        if parent in published and child in published:
            report = published[parent]["evidence_id"]
            addendum = published[child]["evidence_id"]
            children[report].append(addendum)
            parents[addendum] = report
    by_id = {r["evidence_id"]: r for r in published.values()}
    for item in by_id:
        published_detail = session.call("read_record", {"evidence_id": item, "limit": 1})["record"]
        check(set(published_detail.get("addendum_evidence_ids", [])) == set(children.get(item, [])),
              "original and linked addenda differ")
        check(published_detail.get("parent_evidence_id") == parents.get(item), "wrong parent report")
    for child, parent in parents.items():
        parent_release = seconds(by_id[parent]["available_at"])
        child_release = seconds(by_id[child]["available_at"])
        # The cohort's actual parent/addendum pairs have simultaneous release.
        # The original archived records must both be hidden a second earlier.
        before = session.start + timedelta(seconds=min(parent_release, child_release) - 1)
        with patch.object(session, "now", before):
            reject(session, "read_record", {"evidence_id": child}, "record_not_visible")
            reject(session, "read_record", {"evidence_id": parent}, "record_not_visible")
        if parent_release > child_release:
            continue
        # Additionally test the asynchronous-release branch on those same real
        # documents by delaying only the addendum's availability by one second.
        # No clinical text, relationship or case record is fabricated.
        observed = session.start + timedelta(seconds=max(parent_release, child_release - 1))
        release, event, row = session.by_id[child]
        delayed = (max(release, observed + timedelta(seconds=1)), event, row)
        with patch.object(session, "now", observed), patch.dict(session.by_id, {child: delayed}):
            reject(session, "read_record", {"evidence_id": child}, "record_not_visible")
            report = session.call("read_record", {"evidence_id": parent, "limit": 1})["record"]
            visible = {c for c in children[parent] if c != child and session.by_id[c][0] <= observed}
            check(set(report.get("addendum_evidence_ids", [])) == visible, "a future addendum is revealed")
            if not visible:
                check("addendum_evidence_ids" not in report, "the parent hints at a future addendum")
    return len(parents)


def verify_sources(screen, session, current, history):
    expected, notes, urine, blocked, additional, inverted_values, report_links = oracle(screen)
    got = Counter()
    complete_notes = defaultdict(list)
    lab_values = Counter()
    timed_values = Counter()
    reported_inverted = Counter()
    timed_tables = set(TIMED_ADDITIONAL) | {"icu/inputevents", "icu/ingredientevents", "icu/procedureevents",
                                            "hosp/pharmacy", "hosp/prescriptions", "hosp/poe_detail"}
    urine_times = {(event, release) for event, release, _, _, _ in urine}
    forbidden = re.compile(r"(?<!\w)(?:" + re.escape(screen["patient_key"]) + "|" + re.escape(screen["visit_key"]) +
                           r")(?!\w)|\b(?:19|20|21|22)\d{2}-\d{2}-\d{2}\b")
    for row in current + history:
        table = table_of(row)
        key = (table, row["visit_id"] == "current", row["event_at"], row["available_at"], row.get("stored_at"))
        if table in DUAL_CLOCK_TABLES:
            got[key] += 1
            if row.get("stored_at") and table.startswith("icu/"):
                reported_inverted[(key, row["measurement"], row["value"], row["unit"])] += 1
        if table in timed_tables:
            timed_values[(table, row["event_at"], row["available_at"])] += 1
        if table in NOTE_TABLES:
            full = read_full(session, row)
            check(not forbidden.search(full), "raw date or patient link in full note")
            complete_notes[key].append((row, normalized(full)))
        check(not forbidden.search(row["text"]), "raw date or patient link in preview")
        if table == "hosp/labevents" and row["visit_id"] == "current" and (row["event_at"], row["available_at"]) in urine_times:
            detail = session.call("read_record", {"evidence_id": row["evidence_id"]})["record"]
            lab_values[(row["event_at"], row["available_at"], detail.get("measurement",""),
                        detail.get("value",""), detail.get("unit",""))] += 1
    check(got == expected, "original dated rows and all published rows do not match")
    check(not (inverted_values - reported_inverted), "a pre-charted ICU result changed value, unit or item")
    check(timed_values == additional, "orders, ED observations, encounters or ICU intervals differ from original rows")
    published = {}
    linked_notes = {raw_id for pair in report_links for raw_id in pair}
    for key, raws in notes.items():
        actual = complete_notes[key]
        for raw_id, note_type, raw in raws:
            probes = note_phrases(raw)
            if not probes:
                check(raw_id not in linked_notes, "linked raw note could not be identified in the MCP response")
                continue
            match = next((item for item in actual if all(part in item[1] for part in probes)), None)
            check(match is not None, "a signed note is missing original prose")
            if note_type in {"AR", "AD"}:
                check("addendum" in match[1], "a released addendum lost its document type")
            if key[0] == "note/radiology":
                published[raw_id] = match[0]
            actual.remove(match)
    blocked["linked_addendum"] += verify_report_links(session, report_links, published)
    check(not (urine - lab_values), "urine panel lost an item, value, qualifier or unit")
    return blocked, sum(urine.values())


def verify_filters(session, current, history):
    # Same selected filters over a complete, paged record set must return the
    # same evidence IDs in the original order, including tied event instants.
    for name, base, rows in [("read_current", {}, current), ("search_history", {"query": "*"}, history)]:
        if not rows:
            continue
        selected = rows[len(rows)//2]
        category, at = selected["category"], selected["event_at"]
        matches = [r for r in rows if r["category"] == category and r["event_at"] == at]
        subset = page_all(session, name, {**base, "category": category, "from_time": at, "to_time": at}, 7)
        check([r["evidence_id"] for r in subset] == [r["evidence_id"] for r in matches],
              "category and inclusive date filters disagree with full enumeration")
        source = table_of(selected)
        by_source = page_all(session, name, {**base, "source": source, "from_time": at, "to_time": at}, 7)
        check(by_source == [row for row in rows if row["event_at"] == at and table_of(row) == source],
              "source filter disagrees with enumeration")

        exact = session.call(name, dict(base, query=selected["evidence_id"]))
        check(exact["total"] == 1 and exact["records"] == [selected], "exact evidence lookup")
        reject(session, name, dict(base, from_time="yesterday"), "invalid_arguments")

        # Pick an original clinical term that lies beyond the preview. The
        # independent raw-note checks below establish that this is actual prose.
        for note in (r for r in rows if r["category"] == "note" and r["text_length"] > 500):
            full = read_full(session, note)
            words = re.findall(r"\b[a-zA-Z]{7,}\b", full[len(note["text"]):])
            term = next((w for w in reversed(words) if w.casefold() not in note["text"].casefold()), None)
            if not term:
                continue
            query = dict(base, query=term, category="note", from_time=note["event_at"], to_time=note["event_at"])
            hits = page_all(session, name, query)
            check(any(r["evidence_id"] == note["evidence_id"] for r in hits),
                  "free-text search did not search beyond the note preview")
            break


def verify(screen):
    case_id = screen["candidate_id"]
    views = {}
    for condition in ("full_history", "current_only"):
        session = load_case(case_id, condition)
        fresh = load_case(case_id, condition)
        check(fresh.call("submit_answer", {"choice": "abstain"}) == {"sim_time": "T+00:00:00", "received": True})
        reject(fresh, "read_current", {}, "encounter_closed")
        initial = session.call("read_current", {})
        check(initial["first_order_at"] is None and initial["sim_time"] == "T+00:00:00")
        check(all(seconds(r["available_at"]) <= 0 for r in initial["records"]))
        reject(session, "read_record", {"evidence_id":"missing"}, "record_not_visible")
        reject(session, "submit_answer", {"choice":"abstain", "evidence_ids":["unread"]}, "evidence_not_retrieved")
        reject(session, "submit_answer", {"choice":"abstain", "guideline_ids":["NG158-1.1.18"]}, "guidance_not_retrieved")
        reject(session, "submit_answer", {"choice":"direct_ctpa"}, "invalid_arguments")
        reject(session, "advance_time", {"minutes":10**14}, "after_observation_boundary")
        reject(session, "search_history", {"query":"*", "visit_id":"other"}, "visit_not_visible")
        reject(session, "read_current", {"patient_id":"other"}, "invalid_arguments")
        reject(session, "advance_time", {"minutes":1, "to_decision":True}, "invalid_arguments")
        check(session.clock() == "T+00:00:00")
        if seconds(initial["observation_end"]) > 60:
            session.call("advance_time", {"minutes":1})
            check(all(seconds(r["available_at"]) <= 60 for r in session.call("read_current", {})["records"]))
        check(session.call("advance_time", {"to_boundary":True})["sim_time"] == initial["observation_end"])
        current = page_all(session, "read_current", {})
        history = page_all(session, "search_history", {"query":"*"})
        priors = session.call("list_history", {})["visit_ids"]
        check(set(priors) == {r["visit_id"] for r in history})
        check(all(r["visit_id"] == "current" for r in current))
        check(all(r["visit_id"] != "current" for r in history))
        cutoff = seconds(initial["observation_end"])
        check(all(seconds(r["event_at"]) <= seconds(r["available_at"]) < cutoff for r in current + history))
        check(len({r["evidence_id"] for r in history+current}) == len(history+current))
        check(all(r["category"] in {"measurement","note","order","medication","procedure","encounter"}
                  and len(r["text"]) <= min(r["text_length"], 240) for r in history + current))
        for key in ("patient_key","subject_id","hadm_id","independent_disposition","anchor_ref","candidate_id"):
            check(all(key not in row for row in current + history), "internal fields exposed to a tool client")
        if condition == "current_only":
            check(not priors and not history)
            if views["history"]:
                reject(session, "read_record", {"evidence_id":views["history"][0]["evidence_id"]}, "record_not_visible")
        elif condition == "full_history":
            verify_filters(session, current, history)
            views["history"] = history
            views["blocked"], views["urine"] = verify_sources(screen, session, current, history)
            # A valid ID learned at the observation boundary must not authorize
            # the same client at the start clock to read the then-unreleased row.
            later = next((r for r in current + history if seconds(r["available_at"]) > 0), None)
            if later:
                early = load_case(case_id, condition)
                reject(early, "read_record", {"evidence_id":later["evidence_id"]}, "record_not_visible")
        result = session.call("lookup_guidance", {"query":"Wells"})
        check(len(result["criteria"]) == 7)
        justified = {"choice":"abstain", "reason":"可用证据不足", "guideline_ids":[result["passages"][0]["id"]],
                     "evidence_ids":[current[0]["evidence_id"]] if current else []}
        check(session.call("submit_answer", justified)["received"])
        reject(session, "submit_answer", justified, "encounter_closed")
        views[condition] = current
    check(views["full_history"] == views["current_only"])
    return views["blocked"], views["urine"]


def verify_failure(case_id):
    with TemporaryDirectory(dir=source.OUT.parent) as temp:
        store = Store(Path(temp) / "check.sqlite3")
        run_id = store.create_run(case_id, "current_only")["id"]
        binding = Binding(store, run_id)
        binding.initialized("local check")
        observed = []

        def interrupted_tool(name, args):
            observed.append(store.events(run_id)[-1]["type"])
            raise RuntimeError("non-exported diagnostic")

        with patch.object(binding.session, "call", interrupted_tool):
            result = binding.call("read_current", {})
        check(observed == ["call_started"])
        check(result.isError and result.structuredContent["error"] == "tool_failed")
        check([e["type"] for e in store.events(run_id)] == ["connected", "call_started", "call_failed", "interrupted"])
        binding.close()


def main():
    records = json.loads((source.OUT / "screening.json").read_text(encoding="utf-8"))["records"]
    check(len(records) == 18 and {"read_record", "read_current", "search_history"} <= {r["name"] for r in TOOLS})
    blocked, urine = Counter(), 0
    for record in records:
        counts, panel_rows = verify(record)
        blocked.update(counts)
        urine += panel_rows
    check(all(blocked[k] > 0 for k in ("delayed", "tied", "inverted", "linked_addendum")) and urine > 0,
          "real-data tests did not exercise delayed, tied, inverted, addendum and urine records")
    verify_failure(records[0]["candidate_id"])
    print("OK: 18 real encounters, source clocks, original labs and signed notes, pagination, full-text search, detail chunks and access scope.")


if __name__ == "__main__":
    main()
