"""Verify a reviewed, same-patient, length-matched historical control locally.

A review binds approvals to immutable source content. It never supplies clinical
prose to the MCP. A case with an incomplete or stale review has no usable arm.
"""
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import astuple, dataclass, replace
from datetime import datetime
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from .history_sources import Projection, radiology_metadata

CONTROL_DIR = Path(__file__).resolve().parents[1] / "local_work" / "history-controls"
CASE = re.compile(r"S\d{2}")
HASH = re.compile(r"[0-9a-f]{64}")
# A second check for clear terminology; absence of a term never certifies irrelevance.
RELEVANT = re.compile(
    r"\b(?:DVT|VTE|PE|CTPA|Wells|D[- ]?dimer|anticoagula\w*|tachycard\w*|"
    r"ha?emoptysis|pulmonary embol\w*|deep (?:vein|venous) thrombo\w*)\b"
    r"|肺栓塞|深静脉血栓|咯血|抗凝|造影剂过敏|肌酐清除率", re.I)


@dataclass(frozen=True)
class ControlMatch:
    status: str
    rows: tuple = ()

    @property
    def available(self):
        return self.status == "matched"


def review_available(case_id, directory=CONTROL_DIR):
    """Cheap preflight. A file's presence alone does not enable this condition."""
    return bool(isinstance(case_id, str) and CASE.fullmatch(case_id)
                and (Path(directory) / (case_id + ".json")).is_file())


def row_fingerprint(row):
    """Private selector binding content, provenance, metadata and actual timestamps."""
    wire = json.dumps(astuple(row), default=datetime.isoformat, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(wire.encode()).hexdigest()


def history_digest(rows):
    selectors = sorted(row_fingerprint(row) for row in rows)
    return hashlib.sha256("\n".join(selectors).encode("ascii")).hexdigest()


def slot(row):
    # No re-dating of clinical records to make a synthetic match.
    return row.visit, row.when, row.released, len(unicodedata.normalize("NFC", row.text))


def _supplement_rows(case_id, patient, archive, current, boundary, directory, checksum):
    """Optional additional original notes; file names are fixed by the assignment."""
    if not current or not isinstance(checksum, str) or not HASH.fullmatch(checksum):
        raise ValueError("invalid_supplement")
    path = directory / (case_id + ".source.zip")
    if _checksum(path) != checksum:
        raise ValueError("source_changed")
    projection = Projection(archive, patient, current, boundary.isoformat(), "full_history")
    from screening.screen_candidates import rows
    with ZipFile(path) as supplemental:
        details, parents = {}, {}
        if "note/radiology_detail.csv.gz" in supplemental.namelist():
            details, parents = radiology_metadata(rows(supplemental, "note/radiology_detail"), patient)
        for table in ("note/discharge", "note/radiology"):
            if table + ".csv.gz" not in supplemental.namelist():
                continue
            for source in rows(supplemental, table):
                note_id = source["note_id"]
                projected = projection.note_row(table, source, details.get(note_id, ()), parents.get(note_id, ""))
                if projected is not None and projected.visit != current:
                    yield projected


def _match_review(history, candidates, review, current, boundary):
    # Candidate rows have already passed source ownership and visibility validation.
    # Resolve only selectors that the reviewer actually signed off.
    entries = review["records"]
    if not isinstance(entries, list):
        raise ValueError("invalid_record_list")
    wanted = set()
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("irrelevant") is not True or set(entry) - {"row_sha256", "irrelevant", "span"}:
            raise ValueError("unapproved_record")
        selector = entry.get("row_sha256")
        if not isinstance(selector, str) or not HASH.fullmatch(selector):
            raise ValueError("invalid_selector")
        wanted.add(selector)
    by_selector = {}
    for row in candidates:
        selector = row_fingerprint(row)
        if selector in wanted:
            # Resubmission of an identical source export is still one piece of evidence.
            by_selector[selector] = row
    if set(by_selector) != wanted:
        raise ValueError("unresolved_selector")

    approved = []
    used = defaultdict(list)
    for entry in entries:
        selector = entry["row_sha256"]
        row = by_selector[selector]
        if row.visit == current or not row.when <= row.released < boundary:
            raise ValueError("outside_history")
        span = entry.get("span", [0, len(row.text)])
        if (not isinstance(span, list) or len(span) != 2 or any(type(i) is not int for i in span)
                or not 0 <= span[0] < span[1] <= len(row.text)):
            raise ValueError("invalid_span")
        a,b = span
        sliced = (a, b) != (0, len(row.text))
        if sliced and row.category != "note":
            raise ValueError("incomplete_structured_record")
        source_key = row.visit, row.source, row.key
        for seen_selector, left, right in used[source_key]:
            if selector != seen_selector or (a < right and left < b):
                raise ValueError("reused_source")
        used[source_key].append((selector, a, b))
        fragment = row.text[a:b]
        inspected = " ".join([fragment, row.source, *(getattr(row, k, "") for k in ("measurement", "value", "unit"))])
        if not fragment.strip() or RELEVANT.search(inspected):
            raise ValueError("relevance_review_conflict")
        if sliced:
            row = replace(row, text=fragment, key=f"{row.key}@{a}-{b}")
        approved.append(row)

    # The roster is exact. Silently dropping surplus or duplicating short material
    # would change the preregistered control without the reviewer's knowledge.
    if Counter(map(slot, approved)) != Counter(map(slot, history)):
        return ControlMatch("unmatched")
    def visible_content(rows):
        return Counter((r.visit, r.when, r.released, unicodedata.normalize("NFC", r.text)) for r in rows)

    if visible_content(approved) == visible_content(history):
        return ControlMatch("unmatched")
    approved.sort(key=lambda r: (r.released, r.when, r.source, r.key))
    return ControlMatch("matched", tuple(approved))


def match_control(case_id, patient, history, archive, boundary, *, directory=CONTROL_DIR, current=None):
    """Match against exactly the history the full-history arm can browse."""
    if not isinstance(case_id, str) or not CASE.fullmatch(case_id):
        return ControlMatch("review_invalid")
    directory = Path(directory)
    history = tuple(history)
    if not history:
        return ControlMatch("no_prior_history")
    if not review_available(case_id, directory):
        return ControlMatch("review_missing")
    try:
        boundary = datetime.fromisoformat(boundary) if isinstance(boundary, str) else boundary
        if any(row.visit == current or not row.when <= row.released < boundary for row in history):
            return ControlMatch("review_invalid")
        review = json.loads((directory / (case_id + ".json")).read_text(encoding="utf-8"))
        if (not isinstance(review, dict) or review.get("version") != 1 or review.get("case_id") != case_id
                or review.get("subject_id") != patient or not isinstance(review.get("reviewer"), str)
                or not review["reviewer"].strip() or review.get("full_history_sha256") != history_digest(history)):
            return ControlMatch("review_invalid")
        candidates = list(history)
        if "supplement_sha256" in review:
            candidates.extend(_supplement_rows(case_id, patient, archive, current, boundary,
                                               directory, review["supplement_sha256"]))
        return _match_review(history, candidates, review, current, boundary)
    except (ValueError, KeyError, TypeError, OSError, BadZipFile, EOFError):
        return ControlMatch("review_invalid")


def _checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def prepare_review(case_id, patient, historical, archive, boundary, current, directory=CONTROL_DIR):
    """Export a private, unapproved worksheet. Never overwrite an existing review."""
    import tempfile
    directory = Path(directory)
    directory.mkdir(mode=0o700, exist_ok=True, parents=True)
    historical = list(historical)
    draft = {"version": 1, "case_id": case_id, "subject_id": patient, "reviewer": "",
             "full_history_sha256": history_digest(historical), "records": []}
    candidates = list(historical)
    supplement = directory / (case_id + ".source.zip")
    if supplement.exists():
        draft["supplement_sha256"] = _checksum(supplement)
        candidates.extend(_supplement_rows(case_id, patient, archive, current, boundary, directory, draft["supplement_sha256"]))
    # The review contains private source links and note text, in a fresh 0700 directory.
    work = Path(tempfile.mkdtemp(prefix=case_id+"-review-", dir=directory))
    (work / "draft.json").write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
    with (work / "inventory.jsonl").open("w", encoding="utf-8") as output:
        for i, row in enumerate(candidates):
            data = {"bank": "full_history" if i < len(historical) else "supplement",
                    "row_sha256": row_fingerprint(row), "source": row.source, "source_key": row.key,
                    "visit": row.visit, "event_at": row.when.isoformat(), "available_at": row.released.isoformat(),
                    "stored_at": row.stored_at.isoformat() if row.stored_at is not None else None,
                    "category": row.category, "nfc_characters": slot(row)[-1], "text": row.text}
            output.write(json.dumps(data, ensure_ascii=False) + "\n")
    return work


def main():
    import argparse
    from .history_sources import project_rows
    from .live_session import open_assignment

    parser = argparse.ArgumentParser(description="Prepare or validate a local matched-history review.")
    parser.add_argument("case_id")
    parser.add_argument("--prepare", action="store_true", help="export a private worksheet for an authorized reviewer")
    args = parser.parse_args()
    with open_assignment(args.case_id) as (archive, patient, visit, boundary, _):
        _, end, rows = project_rows(archive, patient, visit, boundary, "full_history")
        history = [r for r in rows if r.visit != visit]
        if args.prepare:
            work = prepare_review(args.case_id, patient, history, archive, end, visit)
            print("Private review worksheet:", work)
        else:
            result = match_control(args.case_id, patient, history, archive, end, current=visit)
            print("Matched-history status:", result.status)
            if not result.available:
                raise SystemExit(1)


if __name__ == "__main__":
    main()
