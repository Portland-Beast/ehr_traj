"""Project time-stamped records in the assigned patient's local MIMIC archive.

Source keys, linkage and absolute times are internal. Only clinical fields are
projected. Child rows inherit a timestamp only when they describe that specific
document, transaction, or administration rather than a subsequent update.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, time
from typing import Optional

from screening import screen_candidates as source


TIME_POLICIES = ("strict", "triage_arrival", "legacy_proxy")
UNASSIGNED = "unassigned"
CATEGORIES = ("measurement", "note", "order", "medication", "procedure", "encounter")


@dataclass(frozen=True)
class SourceRow:
    visit: str
    when: datetime
    released: datetime
    source: str
    text: str
    key: str
    category: str
    measurement: str = ""
    value: str = ""
    unit: str = ""
    stored_at: Optional[datetime] = None
    # Internal only. Public links require a visible parent and addendum.
    parent_key: str = ""


def stamp(value):
    return datetime.fromisoformat(value) if value else None


def dated(value, last=False):
    if value:
        return datetime.combine(datetime.fromisoformat(value).date(), time(23, 59, 59) if last else time.min)
    return None


def fields(row, columns):
    """Preserve source qualifiers, ranges, flags and units without value guessing."""
    return " · ".join(f"{k}={row[k]}" for k in columns.split() if row.get(k))


def radiology_metadata(rows, patient):
    grouped = defaultdict(list)
    parents = defaultdict(set)
    for row in rows:
        if row["subject_id"] != patient:
            raise ValueError("source_ownership_mismatch")
        if row["field_name"] in {"exam_name", "exam_code", "cpt_code"} and row["field_value"]:
            grouped[row["note_id"]].append((row["field_ordinal"], row["field_name"] + "=" + row["field_value"]))
        if row["field_name"] == "parent_note_id" and row["field_value"]:
            parents[row["note_id"]].add(row["field_value"])
    metadata = {key: [value for _, value in sorted(details)] for key, details in grouped.items()}
    parent_keys = {key: next(iter(values)) for key, values in parents.items() if len(values) == 1 and key not in values}
    return metadata, parent_keys


YEAR_DATE = re.compile(r"(?<!\d)(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})(?!\d)")
MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
NAMED_DATE = re.compile(
    r"\b(?:" + MONTH + r"[. -]+\d{1,2}(?:st|nd|rd|th)?[,]?[ -]+\d{2,4}|\d{1,2}[- ]" + MONTH + r"[- ,]+\d{2,4})\b",
    re.I,
)
NOTE_ID = re.compile(r"(?<!\w)\d{7,}-(?:[A-Z]{2}-)?\d+\b")
PROVIDER = re.compile(r"\bP\d{3}[A-Z0-9]{2}\b")
ACCESSION = re.compile(
    r"(\b(?:accession|MRN|medical record|specimen ID|account number)\s*(?:number|no\.?|#|:)?\s*)[A-Z]*\d{5,}\b",
    re.I,
)


class Projection:
    def __init__(self, archive, patient, current, boundary, condition):
        self.archive = archive
        self.patient = patient
        self.current = current
        self.boundary = stamp(boundary)
        self.current_only = condition == "current_only"
        self.visits = source.visits_for(archive)
        self.start = stamp(source.visit_start(self.visits[current]))
        if not self.start or not self.boundary or self.start > self.boundary:
            raise ValueError("invalid_local_time_window")
        self.ed = {e["stay_id"]: key for key, v in self.visits.items() for e in v.ed}
        self.icu = {r["stay_id"]: r["hadm_id"] for r in self.read("icu/icustays")}
        keys = {patient, *self.visits, *self.ed, *self.icu}
        keys.update(v.hadm for v in self.visits.values() if v.hadm)
        self.keys = re.compile(
            r"(?<!\w)(?:" + "|".join(re.escape(k) for k in sorted(keys, key=len, reverse=True) if k) + r")(?!\w)"
        )
        self.windows = []
        for key, visit in self.visits.items():
            intervals = [(visit.start, visit.end), *((e["intime"], e["outtime"]) for e in visit.ed)]
            if visit.registration:
                intervals.append(visit.registration)
            self.windows.extend((key, stamp(a), stamp(b)) for a, b in intervals if a and b)
        self.result = []

    def read(self, table):
        for row in source.rows(self.archive, table):
            if "subject_id" in row and row["subject_id"] != self.patient:
                raise ValueError("source_ownership_mismatch")
            yield row

    def visit_for(self, row, when):
        hadm = row.get("hadm_id")
        if hadm:
            return hadm if hadm in self.visits else UNASSIGNED
        stay = row.get("stay_id")
        if stay:
            return self.ed.get(stay) or self.icu.get(stay) or UNASSIGNED
        if not when:
            return UNASSIGNED
        # Use the archive linker's inclusive visit intervals. At a shared
        # end/start instant two matches stay patient-level rather than choosing one.
        matches = {key for key, a, b in self.windows if a <= when <= b}
        return next(iter(matches)) if len(matches) == 1 else UNASSIGNED

    def clean(self, text):
        # Notes in MIMIC are already deidentified. Keep wording and paragraph
        # breaks; suppress absolute dates/pseudonyms that can still occur in text.
        if not any(c.isdigit() for c in text):
            return text

        def relative_date(m):
            value = m.group(0)
            day = None
            try:
                if re.match(r"^\d{4}[-/]", value):
                    y, month, d = map(int, re.split(r"[-/]", value))
                    day = datetime(y, month, d).date()
                elif re.match(r"^\d{1,2}[-/]\d{1,2}[-/]\d{4}(?!\d)", value):
                    month, d, y = map(int, re.split(r"[-/]", value))
                    day = datetime(y, month, d).date()
            except ValueError:
                pass
            return f"[就诊起始日{(day-self.start.date()).days:+d}天]" if day else "[日期已隐去]"

        text = YEAR_DATE.sub(relative_date, text)
        text = NAMED_DATE.sub("[日期已隐去]", text)
        text = NOTE_ID.sub("[记录标识]", text)
        text = self.keys.sub("[关联标识]", text)
        text = PROVIDER.sub("[提供者标识]", text)
        return ACCESSION.sub(r"\1[标识]", text)

    def row(self, r, when, released, table, text, key, category, visit=None, measurement="", value="", unit="",
            stored_at=None, exact_store=True, parent_key=""):
        if not when or not released or max(when, released) >= self.boundary or not text:
            return
        visit = self.visit_for(r, when) if visit is None else visit
        if self.current_only and visit != self.current:
            return
        # Prospective entries can be stored before their observation. Expose
        # them only once both times have passed and retain the original order.
        if released < when:
            stored_at = released if exact_store else None
            table += "（登记早于发生，取较晚时刻）"
            released = when
        elif stored_at is not None and stored_at < when:
            table += "（登记早于发生）"
        return SourceRow(visit, when, released, table, self.clean(text), str(key), category,
                         self.clean(measurement), self.clean(value), self.clean(unit), stored_at, parent_key)

    def add(self, *args, **kwargs):
        record = self.row(*args, **kwargs)
        if record is not None:
            self.result.append(record)

    def note_row(self, table, row, metadata=(), parent_key=""):
        if row["subject_id"] != self.patient:
            raise ValueError("source_ownership_mismatch")
        # Label the addendum only when this independently stored document opens.
        if row.get("note_type") == "AR":
            metadata = ["影像报告补记（addendum，note_type=AR）", *metadata]
        elif row.get("note_type") == "AD":
            metadata = ["出院记录补记（addendum，note_type=AD）", *metadata]
        else:
            parent_key = ""
        text = "\n".join([*metadata, row["text"]]).strip()
        return self.row(row, stamp(row["charttime"]), stamp(row["storetime"]),
                        table + " · charttime / storetime", text, row["note_id"], "note", parent_key=parent_key)

    def labs_and_notes(self):
        lab = {r["itemid"]: r for r in self.read("hosp/d_labitems")}
        for r in self.read("hosp/labevents"):
            when, release = stamp(r["charttime"]), stamp(r["storetime"])
            if not when or not release or max(when, release) >= self.boundary:
                continue
            item = lab.get(r["itemid"], {})
            description = fields(item, "label fluid category") or "项目代码 " + r["itemid"]
            value = fields(r, "value valuenum valueuom ref_range_lower ref_range_upper flag priority comments")
            self.add(
                r,
                when,
                release,
                "hosp/labevents · charttime / storetime",
                description + (" · " + value if value else " · 原行无结果值"),
                r["labevent_id"],
                "measurement",
                measurement=item.get("label") or "项目代码 " + r["itemid"],
                value=r["value"] or r["valuenum"],
                unit=r["valueuom"],
            )
        exams, parents = radiology_metadata(self.read("note/radiology_detail"), self.patient)
        for table in ("note/radiology", "note/discharge"):
            for r in self.read(table):
                note_id = r["note_id"]
                record = self.note_row(table, r, exams.get(note_id, ()), parents.get(note_id, ""))
                if record is not None:
                    self.result.append(record)

    def microbiology_and_omr(self):
        for r in self.read("hosp/microbiologyevents"):
            # Day-only collection is an interval. If a precise same-day release
            # proves the sample already existed, it bounds that interval too.
            release = stamp(r["storetime"]) or dated(r["storedate"], last=True)
            when = stamp(r["charttime"])
            if not when and r["chartdate"] and release:
                lower, upper = dated(r["chartdate"]), dated(r["chartdate"], last=True)
                when = min(upper, release) if lower <= release else upper
            locator = (
                "hosp/microbiologyevents · "
                + ("charttime" if r["charttime"] else "chartdate（保守上界）")
                + " / "
                + ("storetime" if r["storetime"] else "storedate（日末上界）")
            )
            content = fields(
                r,
                "spec_type_desc test_name test_seq org_name isolate_num quantity ab_name dilution_text dilution_comparison dilution_value interpretation comments",
            )
            visit = self.visit_for(r, when if r["charttime"] else None)
            self.add(
                r,
                when,
                release,
                locator,
                content or "微生物记录，未提供结果字段",
                r["microevent_id"],
                "measurement",
                visit,
                measurement=r["test_name"] or r["spec_type_desc"],
                value=fields(
                    r, "org_name ab_name dilution_text dilution_comparison dilution_value interpretation"
                ),
                exact_store=bool(r["storetime"]),
            )
        for i, r in enumerate(self.read("hosp/omr")):
            upper = dated(r["chartdate"], last=True)
            self.add(
                r,
                upper,
                upper,
                "hosp/omr · chartdate（日末上界，具体时刻未知）",
                fields(r, "result_name result_value"),
                i,
                "measurement",
                UNASSIGNED,
                measurement=r["result_name"],
                value=r["result_value"],
            )

    def intensive_care(self):
        items = {r["itemid"]: r for r in self.read("icu/d_items")}
        for table, cols in (
            ("chartevents", "value valuenum valueuom warning"),
            ("datetimeevents", "value valueuom warning"),
            ("outputevents", "value valueuom"),
            (
                "inputevents",
                "amount amountuom rate rateuom ordercategoryname secondaryordercategoryname ordercomponenttypedescription ordercategorydescription patientweight totalamount totalamountuom statusdescription originalamount originalrate",
            ),
            ("ingredientevents", "amount amountuom rate rateuom statusdescription originalamount originalrate"),
            (
                "procedureevents",
                "value valueuom location locationcategory ordercategoryname ordercategorydescription patientweight statusdescription originalamount originalrate",
            ),
        ):
            is_interval = table in {"inputevents", "ingredientevents", "procedureevents"}
            category = (
                "procedure" if table == "procedureevents" else "medication" if is_interval else "measurement"
            )
            for i, r in enumerate(self.read("icu/" + table)):
                when = stamp(r["starttime" if is_interval else "charttime"])
                stored = stamp(r["storetime"])
                if not when or not stored or max(when, stored) >= self.boundary:
                    continue
                # A floor entry sometimes precedes its scheduled start/time.
                # Never describe a completed interval before it has ended.
                item = items.get(r["itemid"], {})
                title = item.get("label") or "项目代码 " + r["itemid"]
                if is_interval:
                    self.add(
                        r,
                        when,
                        stored,
                        f"icu/{table} · starttime / storetime",
                        title + " · 区间起始记录",
                        str(i) + ":start",
                        category,
                    )
                    end = stamp(r["endtime"])
                    if end is None or end < when:
                        continue
                    self.add(
                        r,
                        when,
                        max(end, stored),
                        f"icu/{table} · max(endtime, storetime)",
                        title + " · " + fields(r, cols),
                        str(i) + ":end",
                        category,
                        stored_at=stored if stored < when else None,
                    )
                else:
                    self.add(
                        r,
                        when,
                        stored,
                        f"icu/{table} · charttime / storetime",
                        title + " · " + fields(r, cols),
                        i,
                        category,
                        measurement=title,
                        value=r["value"] or r.get("valuenum", ""),
                        unit=r.get("valueuom", ""),
                    )

    def emergency(self):
        # Triage has no row timestamp. Do not invent an arrival-time release;
        # use the end of its linked ED interval as an explicit study proxy.
        stays = {r['stay_id']: r for r in self.read('ed/edstays')}
        for i, r in enumerate(self.read('ed/triage')):
            stay = stays.get(r['stay_id'], {})
            policy = getattr(self, 'time_policy', 'legacy_proxy')
            if policy == 'strict':
                continue
            field = 'intime' if policy == 'triage_arrival' else 'outtime'
            at = stamp(stay.get(field))
            self.add(r, at, at, f'ed/triage · ED {field}（研究代理；分诊记录时刻未知）',
                     '分诊主诉与测量；不代表离院时状态；不能确认实际开单前可见。\n' +
                     fields(r, 'chiefcomplaint temperature heartrate resprate o2sat sbp dbp pain acuity'),
                     i, 'measurement')
        for table, cols, kind in (
            ("vitalsign", "temperature heartrate resprate o2sat sbp dbp rhythm pain", "measurement"),
            ("medrecon", "name etcdescription", "medication"),
            ("pyxis", "name med_rn", "medication"),
        ):
            for i, r in enumerate(self.read("ed/" + table)):
                # In these ED tables charttime is explicitly the time charted.
                at = stamp(r["charttime"])
                locator = f"ed/{table} · charttime（登记时刻）"
                if table == "vitalsign":
                    documented_units = {
                        "temperature": "°F",
                        "heartrate": "bpm",
                        "resprate": "breaths/min",
                        "o2sat": "%",
                        "sbp": "mmHg",
                        "dbp": "mmHg",
                    }
                    for column in cols.split():
                        if r[column]:
                            unit = documented_units.get(column, "")
                            self.add(
                                r,
                                at,
                                at,
                                locator,
                                f"{column}={r[column]} {unit}".strip(),
                                f"{i}:{column}",
                                kind,
                                measurement=column,
                                value=r[column],
                                unit=unit,
                            )
                else:
                    self.add(r, at, at, locator, fields(r, cols), i, kind)

    def historical_codes(self):
        # Final codes are retrospective clues, never current-visit findings.
        # Discharge is only a study proxy, not a verified coding-release time.
        admissions = {r['hadm_id']: r for r in self.read('hosp/admissions')}
        for table, dictionary, kind in (
            ('hosp/diagnoses_icd', 'hosp/d_icd_diagnoses', 'note'),
            ('hosp/procedures_icd', 'hosp/d_icd_procedures', 'procedure'),
        ):
            titles = {(r['icd_code'], r['icd_version']): r['long_title'] for r in self.read(dictionary)}
            for i, r in enumerate(self.read(table)):
                admission = admissions.get(r['hadm_id'], {})
                at = stamp(admission.get('dischtime'))
                if r['hadm_id'] == self.current or not at or at >= self.start:
                    continue
                self.add(r, at, at, table + ' · prior dischtime（研究代理；编码发布时间未知）',
                         '既往出院编码线索；不是确诊原文；实际编码发布时间未知，需查原文验证。\n' +
                         fields(r, 'icd_code icd_version seq_num chartdate') + ' · ' +
                         titles.get((r['icd_code'], r['icd_version']), ''), i, kind)
        stays = {r['stay_id']: r for r in self.read('ed/edstays')}
        for i, r in enumerate(self.read('ed/diagnosis')):
            stay = stays.get(r['stay_id'], {})
            at = stamp(stay.get('outtime'))
            if self.ed.get(r['stay_id']) == self.current or not at or at >= self.start:
                continue
            self.add(r, at, at, 'ed/diagnosis · prior ED outtime（研究代理；编码发布时间未知）',
                     '既往急诊编码线索；需查原文验证，不能视为本次诊断。\n' +
                     fields(r, 'icd_code icd_version icd_title seq_num'), i, 'note')

    def orders_and_medicines(self):
        details = defaultdict(list)
        consult_status = defaultdict(list)
        consult_time = defaultdict(list)
        stable_fields = {
            "Admit to",
            "Indication",
            "Code status",
            "Transfer to",
            "Admit category",
            "Discharge When",
            "Level of Urgency",
            "Tubes & Drains type",
        }
        for r in self.read("hosp/poe_detail"):
            key = r["poe_id"], r["poe_seq"]
            if r["field_name"] in stable_fields:
                details[key].append(r["field_name"] + "=" + r["field_value"])
            elif r["field_name"] == "Consult Status":
                consult_status[key].append(r["field_value"])
            elif r["field_name"] == "Consult Status Time":
                consult_time[key].append(r["field_value"])
        issued = {}
        for r in self.read("hosp/poe"):
            at = stamp(r["ordertime"])
            if not at:
                continue
            key = r["poe_id"], r["poe_seq"]
            issued[key] = at
            # order_status and forward links are overwritten during the stay.
            content = " · ".join([fields(r, "transaction_type order_type order_subtype"), *details[key]])
            self.add(r, at, at, "hosp/poe · ordertime", content, r["poe_id"], "order")
            # Status can change later. Only a unique status/time pair on this
            # exact transaction supports an independently dated status entry.
            states, times = consult_status.get(key, ()), consult_time.get(key, ())
            if len(states) == len(times) == 1 and states[0] and re.fullmatch(
                    r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d(?::\d\d(?:\.\d+)?)?", times[0].strip()):
                try:
                    changed = stamp(times[0].strip())
                except ValueError:
                    continue
                self.add(r, changed, max(at, changed), "hosp/poe_detail · Consult Status Time / ordertime",
                         "Consult Status=" + states[0], r["poe_id"], "order")
        med_entry = {}
        for r in self.read("hosp/pharmacy"):
            at = stamp(r["entertime"])
            if not at:
                continue
            med_entry[r["pharmacy_id"]] = at
            content = fields(
                r,
                "medication proc_type route frequency disp_sched infusion_type sliding_scale lockout_interval basal_rate one_hr_max doses_per_24_hrs duration duration_interval",
            )
            self.add(r, at, at, "hosp/pharmacy · entertime", content, r["pharmacy_id"], "medication")
            verified = stamp(r["verifiedtime"])
            if verified and verified >= at:
                self.add(
                    r,
                    verified,
                    verified,
                    "hosp/pharmacy · verifiedtime",
                    "药房核验记录 · " + fields(r, "medication route"),
                    r["pharmacy_id"],
                    "medication",
                )
        for i, r in enumerate(self.read("hosp/prescriptions")):
            # Require linked entry time, never infer prescribing time from
            # starttime or reveal the final stop date of an active order.
            parent = [t for t in (med_entry.get(r["pharmacy_id"]), issued.get((r["poe_id"], r["poe_seq"]))) if t]
            if parent:
                at = max(parent)
                self.add(
                    r,
                    at,
                    at,
                    "hosp/prescriptions · 关联处方登记",
                    fields(
                        r,
                        "drug_type drug prod_strength form_rx dose_val_rx dose_unit_rx form_val_disp form_unit_disp doses_per_24_hrs route",
                    ),
                    i,
                    "medication",
                )
        detail = defaultdict(list)
        for r in self.read("hosp/emar_detail"):
            content = fields(
                r,
                "administration_type complete_dose_not_given dose_due dose_due_unit dose_given dose_given_unit product_amount_given product_unit product_description product_description_other prior_infusion_rate infusion_rate infusion_rate_adjustment infusion_rate_adjustment_amount infusion_rate_unit route infusion_complete completion_interval new_iv_bag_hung continued_infusion_in_other_location restart_interval side site",
            )
            if content:
                detail[(r["emar_id"], r["emar_seq"])].append(content)
        for r in self.read("hosp/emar"):
            content = "\n".join([fields(r, "medication event_txt"), *detail[(r["emar_id"], r["emar_seq"])]])
            self.add(
                r,
                stamp(r["charttime"]),
                stamp(r["storetime"]),
                "hosp/emar · charttime / storetime",
                content,
                r["emar_id"],
                "medication",
            )

    def encounters(self):
        for r in self.read("hosp/admissions"):
            for column, cols, title in (
                ("edregtime", "", "急诊登记"),
                ("admittime", "admission_type admission_location", "住院登记"),
                ("edouttime", "", "离开急诊"),
                ("dischtime", "discharge_location", "住院出院"),
            ):
                at = stamp(r[column])
                content = fields(r, cols)
                self.add(
                    r,
                    at,
                    at,
                    "hosp/admissions · " + column,
                    title + (" · " + content if content else ""),
                    r["hadm_id"],
                    "encounter",
                )
        for table, types in (
            (
                "ed/edstays",
                (("intime", "arrival_transport", "急诊就诊开始"), ("outtime", "disposition", "急诊就诊结束")),
            ),
            ("icu/icustays", (("intime", "first_careunit", "进入 ICU"), ("outtime", "last_careunit", "离开 ICU"))),
            (
                "hosp/transfers",
                (("intime", "eventtype careunit", "转运/病区记录"), ("outtime", "careunit", "离开病区")),
            ),
            ("hosp/services", (("transfertime", "prev_service curr_service", "转科记录"),)),
        ):
            for i, r in enumerate(self.read(table)):
                for column, cols, title in types:
                    at = stamp(r[column])
                    self.add(r, at, at, table + " · " + column, title + " · " + fields(r, cols), i, "encounter")


def project_rows(archive, patient, current, boundary, condition, *, time_policy="legacy_proxy"):
    if time_policy not in TIME_POLICIES:
        raise ValueError("invalid_time_policy")
    projection = Projection(archive, patient, current, boundary, condition)
    projection.time_policy = time_policy
    projection.labs_and_notes()
    projection.microbiology_and_omr()
    projection.intensive_care()
    projection.emergency()
    if time_policy == "legacy_proxy":
        projection.historical_codes()
    projection.orders_and_medicines()
    projection.encounters()
    return projection.start, projection.boundary, projection.result
