"""Regression checks for matched-history provenance, timing and length. No patient files."""
import csv
import gzip
import io
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

from . import history_control as control
from .history_sources import SourceRow, radiology_metadata


BASE = datetime(2001, 1, 1)
AT = BASE + timedelta(days=1)
END = BASE + timedelta(days=10)
CASE, PATIENT, PRIOR, CURRENT = "S01", "10101010", "h-prior", "h-current"


def gztable(headers, rows):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers.split())
    writer.writerows(rows)
    return gzip.compress(buf.getvalue().encode())


def source_row(text="DVT?", key="original", when=AT, released=AT):
    return SourceRow(PRIOR, when, released, "note/discharge · charttime / storetime", text, key, "note")


class MatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / (CASE + ".json")
        bundle = io.BytesIO()
        with ZipFile(bundle, "w") as archive:
            archive.writestr("hosp/admissions.csv.gz", gztable(
                "hadm_id admittime dischtime edregtime edouttime",
                [[PRIOR, BASE.isoformat(), AT.isoformat(), "", ""],
                 [CURRENT, END.isoformat(), (END+timedelta(days=1)).isoformat(), "", ""]]))
            archive.writestr("ed/edstays.csv.gz", gztable("stay_id hadm_id intime outtime", []))
            archive.writestr("icu/icustays.csv.gz", gztable("subject_id stay_id hadm_id", []))
        self.archive = ZipFile(bundle)
        self.addCleanup(self.archive.close)
        self.history = [source_row()]
        self.neutral = source_row("Book", key="extra")

    def supplement(self, patient=PATIENT, released=AT, when=AT, text="Book"):
        path = self.root/(CASE+".source.zip")
        with ZipFile(path, "w") as archive:
            archive.writestr("note/discharge.csv.gz", gztable(
                "subject_id hadm_id charttime storetime note_id text",
                [[patient, PRIOR, when.isoformat(), released.isoformat(), "extra", text]]))
        return control._checksum(path)

    def write(self, selections=None, checksum=None, **override):
        rows = [self.neutral] if selections is None else selections
        review = {"version": 1, "case_id": CASE, "subject_id": PATIENT, "reviewer": "local reviewer",
                  "full_history_sha256": control.history_digest(self.history),
                  "records": [{"row_sha256": control.row_fingerprint(r), "irrelevant": True} for r in rows]}
        if checksum:
            review["supplement_sha256"] = checksum
        review.update(override)
        self.path.write_text(json.dumps(review))

    def result(self):
        return control.match_control(CASE, PATIENT, self.history, self.archive, END, current=CURRENT, directory=self.root)

    def test_missing_empty_or_unmatched_arm_stays_unavailable(self):
        self.assertEqual(self.result().status, "review_missing")
        self.write([])
        self.assertEqual(self.result().status, "unmatched")
        self.history = []
        self.assertEqual(self.result().status, "no_prior_history")

    def test_same_patient_matching_record_keeps_real_metadata(self):
        self.write(checksum=self.supplement())
        match = self.result()
        self.assertTrue(match.available)
        self.assertEqual([self.neutral], list(match.rows))
        self.assertNotEqual(match.rows[0].text, self.history[0].text)

    def test_supplement_keeps_inverted_source_time_and_conservative_release(self):
        stored = AT - timedelta(hours=1)
        checksum = self.supplement(released=stored)
        expected = replace(self.neutral, stored_at=stored, source=self.neutral.source + "（登记早于发生，取较晚时刻）")
        self.write([expected], checksum)
        self.assertEqual(self.result().rows, (expected,))
        self.write([expected], self.supplement(when=END, released=stored))
        self.assertFalse(self.result().available)

    def test_report_relationship_is_only_a_unique_explicit_parent(self):
        def detail(note, field, value):
            return dict(subject_id=PATIENT, note_id=note, field_name=field, field_value=value, field_ordinal="1")
        metadata, parents = radiology_metadata([
            detail("first", "addendum_note_id", "second"), detail("second", "parent_note_id", "first"),
            detail("second", "parent_note_id", "first"), detail("second", "exam_name", "Reading"),
            detail("ambiguous", "parent_note_id", "first"), detail("ambiguous", "parent_note_id", "second"),
            detail("self", "parent_note_id", "self")], PATIENT)
        self.assertEqual(metadata, {"second": ["exam_name=Reading"]})
        self.assertEqual(parents, {"second": "first"})

    def test_patient_hash_timing_and_relevance(self):
        self.write(checksum=self.supplement(patient="another"))
        self.assertFalse(self.result().available)
        self.write(checksum=self.supplement(), subject_id="another")
        self.assertFalse(self.result().available)
        self.write(checksum="0"*64)
        self.assertFalse(self.result().available)
        self.write(checksum=self.supplement(released=END))
        self.assertFalse(self.result().available)
        shifted = replace(self.neutral, released=AT+timedelta(minutes=1))
        self.write([shifted], self.supplement(released=shifted.released))
        self.assertEqual(self.result().status, "unmatched")
        self.write(self.history)
        self.assertEqual(self.result().status, "review_invalid")  # obvious target evidence
        self.write(checksum=self.supplement(), full_history_sha256="0"*64)
        self.assertEqual(self.result().status, "review_invalid")

    def test_reviewed_note_excerpt_and_nfc_length(self):
        self.history = [source_row("àà")]
        text = "xxe\u0301e\u0301xx"
        row = replace(self.neutral, text=text)
        approve = {"row_sha256": control.row_fingerprint(row), "irrelevant": True, "span": [2, 6]}
        self.write(checksum=self.supplement(text=text), records=[approve])
        out = self.result()
        self.assertTrue(out.available)
        self.assertEqual(out.rows[0].text, "e\u0301e\u0301")
        self.history = [source_row("éé")]
        self.write(checksum=self.supplement(text=text), records=[approve])
        self.assertEqual(self.result().status, "unmatched")
        self.write(checksum=self.supplement(text=text), records=[approve, approve])
        self.assertEqual(self.result().status, "review_invalid")
        self.write(checksum=self.supplement(text=text), records=[dict(approve,irrelevant=False)])
        self.assertEqual(self.result().status, "review_invalid")

    def test_immutable_review_no_prose_override_no_automatic_activation(self):
        checksum = self.supplement()
        draftdir = control.prepare_review(CASE, PATIENT, self.history, self.archive, END, CURRENT, directory=self.root)
        self.assertTrue((draftdir/"inventory.jsonl").is_file())
        self.assertFalse(control.review_available(CASE, self.root))
        entry = {"row_sha256":control.row_fingerprint(self.neutral), "irrelevant":True, "text":"free new text"}
        self.write(checksum=checksum,records=[entry])
        self.assertFalse(self.result().available)


if __name__ == "__main__":
    unittest.main()
