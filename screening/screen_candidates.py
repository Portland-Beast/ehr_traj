"""Create a local, traceable feasibility screen from the Reviewer 03 delivery.

Run from any directory. Only aggregate counts are printed. Patient-level
artifacts are written under the ignored local_work/screening directory.
"""

import csv
import gzip
import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "reviewer_03/patient_packages"
OUT = ROOT / "local_work/screening"
SEED = "ECE449-PE-checkpoint-v1"
DD = re.compile(r"\bD[\s-]*dimer[s]?\b", re.I)
PE = r"(?:\bPEs?\b|\bpulmonary\s+(?:(?:artery|arterial)\s+)?(?:thrombo)?embol\w*)"
PE_MENTION = re.compile(PE, re.I)
PE_QUESTION = re.compile(
    rf"(?:r/?o\b|rule[sd]?\s+out|ruling\s+out|exclud\w*|evaluat\w*|eval\b|assess\w*|check\b|"
    rf"question\b|concern\w*|suspec\w*|possible|probab\w*|look\w*\s+for|risk\s+(?:of|for))"
    rf"[^.;!?]{{0,55}}?{PE}|[?]\s*{PE}|{PE}\s*[?]", re.I)
PE_PROTOCOL = re.compile(
    r"\b(?:CTPA|PE\s+protocol)\b|pulmonary\s+(?:arter(?:y|ies|ial)|embol(?:us|ism))"
    r".{0,34}?(?:protocol|phase|angiogra)|(?:bolus|tim(?:ed|ing)|opacif\w*|contrast)"
    r".{0,65}?pulmonary arter(?:y|ies|ial)", re.I)
AORTA = re.compile(r"\b(?:dissection|aneurysm|TAVR|EVAR|TEVAR|endoleak)\b|aortic (?:root|valve|repair|graft|arch|protocol)", re.I)
CHEST_CTA = re.compile(r"\bCTA\s+(?:of (?:the )?)?(?:the )?(?:chest|thorax)|\bchest CTA\b|\bCTPA\b", re.I)
CHEST_CT = re.compile(r"\bCT(?:A)?\s+(?:of (?:the )?)?(?:chest|thorax|pulmonary)", re.I)
SECTION = re.compile(
    r"\b(EXAMINATION|EXAM|TYPE OF EXAM|CLINICAL INDICATION|CLINICAL HISTORY|HISTORY|"
    r"REASON FOR (?:EXAMINATION|EXAM|STUDY)|INDICATIONS?|CLINICAL INFORMATION|QUESTION|"
    r"TECHNIQUE|PROTOCOL|COMPARISON|FINDINGS|IMPRESSION|CONCLUSION)\s*:", re.I)
INTENT_SECTIONS = {"INDICATION", "INDICATIONS", "CLINICAL INDICATION", "CLINICAL HISTORY",
                   "HISTORY", "REASON FOR EXAMINATION", "REASON FOR EXAM",
                   "REASON FOR STUDY", "CLINICAL INFORMATION", "QUESTION"}
STRATA = ("D-dimer", "疑似直接 CTPA", "胸部 CTA 排假阳性")
INSUFFICIENT = "证据不足"
EXCLUDE = "排除"


def rows(z, table):
    with z.open(table + ".csv.gz") as member, gzip.open(member, "rt", newline="") as stream:
        yield from csv.DictReader(stream)


def flat(text):
    return " ".join(text.split())


def sections(text):
    parts = defaultdict(list)
    hits = list(SECTION.finditer(text))
    for i, hit in enumerate(hits):
        stop = hits[i + 1].start() if i + 1 < len(hits) else len(text)
        parts[hit[1].upper()].append(flat(text[hit.end():stop]))
    return parts


def clip(text, limit=270):
    return text if len(text) <= limit else text[:limit-1] + "…"


def near(text, match):
    return flat(text[max(0, match.start()-95):match.end()+110])


@dataclass
class Visit:
    key: str
    start: str
    end: str
    hadm: str
    ed: list = field(default_factory=list)
    registration: tuple = ()


def visits_for(z):
    visits = {}
    for a in rows(z, "hosp/admissions"):
        key = a["hadm_id"]
        v = visits[key] = Visit(key, a["admittime"], a["dischtime"], key)
        if a["edregtime"] and a["edouttime"]:
            v.registration = (a["edregtime"], a["edouttime"])
    for e in rows(z, "ed/edstays"):
        key = e["hadm_id"] or "ED-" + e["stay_id"]
        if key not in visits:
            visits[key] = Visit(key, e["intime"], e["outtime"], e["hadm_id"])
        v = visits[key]
        # ED intervals are matched separately below; do not bridge gaps to an admission.
        v.ed.append(e)
    return visits


def visit_start(v):
    return min([v.start] + list(v.registration[:1]) + [e["intime"] for e in v.ed if e["intime"]])


def link_visit(row, visits, time_field="charttime"):
    hadm = row["hadm_id"]
    if hadm:
        return (hadm, "HADM 原始关联") if hadm in visits else ("", "未知住院号")
    time = row[time_field]
    matches = set()
    for key, v in visits.items():
        times = [(v.start,v.end)] + [(e["intime"],e["outtime"]) for e in v.ed]
        if v.registration:
            times.append(v.registration)
        if any(start and end and start <= time <= end for start,end in times):
            matches.add(key)
    if len(matches) == 1:
        return matches.pop(), "缺 HADM，同患者 ED/住院时间窗唯一"
    return "", "多重匹配" if matches else "时间窗外"


def classify_scan(names, text):
    name = " / ".join(names)
    parts = sections(text)
    intent = " ".join(s for k, parts_ in parts.items() if k in INTENT_SECTIONS for s in parts_)
    technical = " ".join(s for k in ("EXAMINATION", "EXAM", "TECHNIQUE", "PROTOCOL") for s in parts[k])
    protocol = bool(PE_PROTOCOL.search(technical))
    # An incidental mention in the findings, noncontrast CT, a future plan or an
    # examination of another organ alone does not establish a CTPA.
    chest_cta = bool(CHEST_CTA.search(name))
    chest_ct = bool(CHEST_CT.search(name)) and "W/O CONTRAST" not in name.upper()
    if not (chest_cta or (chest_ct and protocol)):
        return None
    pe, query, aorta = bool(PE_MENTION.search(intent)), bool(PE_QUESTION.search(intent)), bool(AORTA.search(intent))
    if query and (protocol or chest_cta):
        tag = "PE 检查意图"
    elif pe or protocol:
        tag = "PE 线索待复核"
    elif aorta and AORTA.search(technical + " " + name + " " + " ".join(parts["IMPRESSION"])):
        tag = "主动脉靶向"
    else:
        tag = "胸部 CTA 意图未定"
    return {"exam": name, "intent": intent, "technique": technical, "protocol": protocol,
            "tag": tag, "dd_in_indication": bool(DD.search(intent))}


def events_for(z, visits, coverage):
    labs = {r["itemid"] for r in rows(z, "hosp/d_labitems") if DD.fullmatch(r["label"].strip())}
    by_visit = defaultdict(lambda: {"dd": [], "ct": []})
    for r in rows(z, "hosp/labevents"):
        if r["itemid"] not in labs:
            continue
        key, link = link_visit(r, visits)
        coverage["D-dimer 记录 · " + link] += 1
        if key:
            by_visit[key]["dd"].append(dict(kind="dd", time=r["charttime"], stored=r["storetime"],
                                             id=r["labevent_id"], item=r["itemid"], link=link))
    names = defaultdict(list)
    for r in rows(z, "note/radiology_detail"):
        if r["field_name"] == "exam_name":
            names[r["note_id"]].append(r["field_value"].strip())
    for r in rows(z, "note/radiology"):
        if r["note_type"] != "RR":
            continue
        scan = classify_scan(names[r["note_id"]], r["text"])
        if not scan:
            continue
        key, link = link_visit(r, visits)
        coverage["胸部 CTA/PE 协议报告 · " + link] += 1
        if key:
            by_visit[key]["ct"].append(dict(kind="ct", time=r["charttime"], stored=r["storetime"],
                                              id=r["note_id"], link=link, **scan))
    for events in by_visit.values():
        for events_of_kind in events.values():
            events_of_kind.sort(key=lambda e: (e["time"], e["id"]))
    return by_visit


def group_events(events):
    dd, scans = events["dd"], events["ct"]
    suspected = [s for s in scans if s["tag"] in {"PE 检查意图", "PE 线索待复核"}]
    if dd and (not suspected or dd[0]["time"] <= suspected[0]["time"]):
        return STRATA[0], "双入口" if suspected else "化验入口", dd[0]
    if suspected:
        first = suspected[0]
        if first["tag"] == "PE 检查意图" and not first["dd_in_indication"]:
            return STRATA[1], "有 PE 检查意图", first
        return "其他候选", "顺序或检查意图未定", first
    if scans and not dd and all(s["tag"] == "主动脉靶向" for s in scans):
        return STRATA[2], "主动脉靶向", scans[0]
    return "其他候选", "胸部 CTA 意图未定", scans[0]


def discover():
    pool, coverage = [], Counter()
    paths = sorted(PACKS.glob("patient-*.zip"))
    for path in paths:
        with ZipFile(path) as z:
            patient = next(rows(z, "hosp/patients"))
            sid = patient["subject_id"]
            visits = visits_for(z)
            for key, events in events_for(z, visits, coverage).items():
                group, stratum, first = group_events(events)
                age = int(patient["anchor_age"]) + int(first["time"][:4]) - int(patient["anchor_year"])
                if age <= 18:  # conservative at the boundary of year-based estimation
                    coverage["年龄边界需复核"] += 1
                    continue
                pool.append(dict(sid=sid, visit=key, group=group, stratum=stratum, first=first,
                                 events=events, order=hashlib.sha256(
                                     f"{SEED}|{sid}|{key}".encode()).hexdigest()))
    counts = Counter(c["group"] for c in pool)
    return sorted(pool, key=lambda c: c["order"]), {"packages": len(paths),
            "candidate_visit_pool": dict(counts), "source_linkage": dict(coverage)}


def select(pool):
    selected, used = [], set()

    def take(group, number, stratum=None):
        for c in pool:
            if number <= 0:
                break
            if c["sid"] in used or c["group"] != group or (stratum and c["stratum"] != stratum):
                continue
            selected.append(c)
            used.add(c["sid"])
            number -= 1

    take(STRATA[0], 2, "双入口")
    take(STRATA[0], 8 - len(selected))
    take(STRATA[1], 8)
    take(STRATA[2], 2)
    for i, c in enumerate(selected, 1):
        c["candidate_id"] = f"S{i:02d}"
    return selected


WELLS = {
    "DVT 体征": r"(?:unilateral|leg|calf|lower extremity).{0,23}(?:swelling|tenderness)",
    "PE 比其他诊断更可能": r"(?:PE|pulmonary embol\w*) (?:is |was )?(?:most|more) likely|Wells(?:'|’)? (?:score|criteria)",
    "咯血": r"\bha?emoptysis\b|cough(?:ed|ing)? up blood",
    "近期手术或制动": r"recent (?:surgery|operation|immobili[sz]ation)|\bbedbound\b|post[- ]operative",
    "活动性恶性肿瘤": r"metastatic|chemotherapy|palliative (?:care|treatment)|active (?:cancer|malignan)",
}
VTE = re.compile(r"\bDVT\b|deep (?:vein|venous) thrombosis|\bpulmonary (?:thrombo)?embol(?:ism|us|i)\b", re.I)
ICD_VTE = re.compile(r"^(?:I26|I824|I825|Z86711|Z86718|4151|4534|4535|V1251|V1255)")
CONTRAST = re.compile(r"(?:contrast|iodin\w*).{0,24}(?:allerg|anaphyla)|(?:allerg\w*|anaphyla\w*).{0,24}(?:contrast|iodin)", re.I)


def local_evidence(c, z):
    visits = visits_for(z)
    v = visits[c["visit"]]
    first, group = c["first"], c["group"]
    start, anchor = visit_start(v), first["time"]
    subject, evidence = c["sid"], []
    admissions = {a["hadm_id"]: a for a in rows(z, "hosp/admissions")}
    def add(topic, state, ref="", clock="", detail=""):
        evidence.append({"topic": topic, "state": state, "ref": ref, "clock": clock, "detail": clip(detail, 390)})

    for e in c["events"]["dd"]:
        add("D-dimer 化验", "筛查线索", "hosp/labevents · "+e["id"], e["time"],
            f"itemid {e['item']}。{e['link']}。结果入库 {e['stored'] or '缺失'}。采样时间仅用于事件排序。")
    for s in c["events"]["ct"]:
        ref = "note/radiology + radiology_detail · "+s["id"]
        add("胸部影像", s["tag"], ref, s["time"], f"{s['exam']}。{s['link']}。报告入库 {s['stored'] or '缺失'}。")
        add("检查意图", "回顾性报告所列", ref, s["stored"], s["intent"] or "未定位到具名适应证段落。")
        if s["technique"]:
            m = PE_PROTOCOL.search(s["technique"]) or AORTA.search(s["technique"])
            add("扫描方案", "影像协议", ref, s["stored"], near(s["technique"], m) if m else s["technique"])

    # Resolve target-vs-generic order names by POE ID. A time match to a
    # generic order is a review lead, never an exact target order.
    details = defaultdict(list)
    for d in rows(z, "hosp/poe_detail"):
        details[d["poe_id"]].append((d["field_name"], d["field_value"]))
    exact, generic = [], []
    for r in rows(z, "hosp/poe"):
        if not (start <= r["ordertime"] <= anchor and r["transaction_type"] == "New"):
            continue
        if r["order_type"] not in {"Lab", "Radiology"}:
            continue
        if link_visit(r, visits, "ordertime")[0] != v.key:
            continue
        name = " ".join([r["order_subtype"]] + [val for k, val in details[r["poe_id"]] if k.lower() != "indication"])
        target_name = DD.search(name) if r["order_type"] == "Lab" else re.search(
            r"\bCTPA\b|pulmonary (?:artery |CT )?angiogra|PE protocol", name, re.I)
        if target_name:
            exact.append(r)
        elif ((first["kind"] == "dd" and r["order_type"] == "Lab") or
              (first["kind"] == "ct" and r["order_subtype"] in {"CT Scan", "Angio"})):
            generic.append(r)
    for r in sorted(generic, key=lambda r: r["ordertime"], reverse=True)[:3]:
        add("医嘱候查", "通用 POE；尚不能绑定目标", "hosp/poe · "+r["poe_id"], r["ordertime"],
            f"{r['order_type']} / {r['order_subtype'] or '无检查子类'}。截至观察锚点共有 {len(generic)} 条同类新医嘱。")
    if not generic and not exact:
        add("医嘱候查", "未定位同类新医嘱", "hosp/poe + poe_detail", "",
            "在已关联的就诊、从就诊开始至首个观察事件的窗口内，未找到对应类别的新医嘱。")
    for r in exact:
        add("具名医嘱", "需核实 PE 意图及首次顺序", "hosp/poe · "+r["poe_id"], r["ordertime"], r["order_subtype"])

    all_notes = [(table, n) for table in ("note/discharge", "note/radiology") for n in rows(z, table)]
    prior = {key for key,a in admissions.items() if a["dischtime"] and a["dischtime"] < start and key != v.hadm}
    prior_notes = [(t,n) for t,n in all_notes if n["hadm_id"] in prior and n["storetime"] and n["storetime"] < start]
    current_notes = [(t,n) for t,n in all_notes if link_visit(n, visits)[0] == v.key]
    ed_ids = {e["stay_id"] for e in v.ed}
    signed = [(t,n) for t,n in current_notes if start <= n["storetime"] < anchor and n["charttime"] < anchor]
    signed.sort(key=lambda x: x[1]["storetime"], reverse=True)
    def note_clues(topic, regex, notes, state, max_count=2):
        found = 0
        for table,n in notes:
            tx = flat(n["text"])
            m = regex.search(tx)
            if m:
                add(topic,state,table+" · "+n["note_id"],n["storetime"],near(tx,m))
                found += 1
                if found == max_count:
                    break
        return found

    # Discharge summaries may explain intent retrospectively. Do not use these
    # statements as evidence that was available when deciding on the first test.
    dd_context = note_clues("D-dimer 用途", DD, [(t,n) for t,n in current_notes if t == "note/discharge"],
                            "回顾性叙述；待确认对应本次目标检测") if c["events"]["dd"] else 0
    linked_dd_pe = False
    if c["events"]["dd"]:
        for t,n in current_notes:
            if t != "note/discharge":
                continue
            text = flat(n["text"])
            for m in DD.finditer(text):
                window = text[max(0,m.start()-220):m.end()+220]
                if PE_MENTION.search(window):
                    add("D-dimer 用途","出院叙述同时提及 PE 和 D-dimer；需核实关联",t+" · "+n["note_id"],n["storetime"],window)
                    linked_dd_pe = True
                    break
    prior_codes = [r for r in rows(z, "hosp/diagnoses_icd") if r["hadm_id"] in prior
                   and ICD_VTE.match(r["icd_code"].replace(".", "").strip())]
    if prior_codes:
        q = max(prior_codes, key=lambda r: admissions[r["hadm_id"]]["dischtime"])
        add("既往 DVT/PE", "既往编码线索待验证", f"hosp/diagnoses_icd · {q['hadm_id']}/{q['seq_num']}",
            admissions[q["hadm_id"]]["dischtime"], f"ICD-{q['icd_version']} {q['icd_code']}。待区分既往确诊、病史码及其他静脉血栓。")
    prior_notes.sort(key=lambda x:x[1]["storetime"], reverse=True)
    found_prior = note_clues("既往 DVT/PE", VTE, prior_notes, "既往已签署文本线索，需判定肯否、部位和时态")
    history = "既往编码＋文本待核" if prior_codes and found_prior else (
        "既往编码待核" if prior_codes else "既往文本待核" if found_prior else "既往史未知")
    if not found_prior and not prior_codes:
        add("既往 DVT/PE", "未知", "hosp/diagnoses_icd + note/discharge + note/radiology", "",
            f"目标就诊前结束的住院 {len(prior)} 次，已签署可关联文本 {len(prior_notes)} 份。无命中不能记为阴性。")
    # Use genuinely available timestamps when present. ED charttime-only values
    # and triage rows without a timestamp carry their own qualification.
    hr_rows = [(r["charttime"],r["heartrate"],"ed/vitalsign · "+r["stay_id"]+"/"+r["charttime"])
               for r in rows(z,"ed/vitalsign") if r["stay_id"] in ed_ids and start <= r["charttime"] < anchor and r["heartrate"]]
    hr_items = {r["itemid"] for r in rows(z,"icu/d_items") if r["label"].lower()=="heart rate"}
    hr_rows += [(r["storetime"],r["valuenum"],"icu/chartevents · "+r["stay_id"]+"/"+r["itemid"]+"/"+r["charttime"])
                for r in rows(z,"icu/chartevents") if r["itemid"] in hr_items and v.hadm and r["hadm_id"] == v.hadm
                and start <= r["charttime"] < anchor and start <= r["storetime"] < anchor and r["valuenum"]]
    if hr_rows:
        ts, val, ref = max(hr_rows)
        add("心率 >100 次/分", "观察锚点前记录，开单前可见性待核", ref, ts, f"心率 {val} 次/分。ED 只有 charttime，ICU 此处采用 storetime。")
    else:
        tr = next((r for r in rows(z,"ed/triage") if r["stay_id"] in ed_ids and r["heartrate"]), None)
        add("心率 >100 次/分", "分诊无精确记录时刻" if tr else "未知",
            "ed/triage · "+tr["stay_id"] if tr else "ed/vitalsign + icu/chartevents", "",
            f"分诊心率 {tr['heartrate']} 次/分；先后关系待核。" if tr else "观察锚点前未找到可定位心率。")
    for item, pat in WELLS.items():
        if not note_clues(item, re.compile(pat,re.I), signed, "锚点前签署线索；临床含义与开单前可见性待核", 1):
            add(item,"未知","目标就诊 · 已签署病历检索", "",
                f"观察锚点前可关联、具签署时间的记录 {len(signed)} 份；此条目尚无可用结论。")
    latest_cr = []
    cr_ids = {r["itemid"] for r in rows(z,"hosp/d_labitems") if r["label"].strip().lower()=="creatinine" and r["fluid"].lower()=="blood"}
    for r in rows(z,"hosp/labevents"):
        if r["itemid"] in cr_ids and r["storetime"] and r["storetime"] < anchor and r["charttime"] < anchor and r["valuenum"]:
            latest_cr.append(r)
    if latest_cr:
        r = max(latest_cr,key=lambda r:r["storetime"])
        add("CTPA 适用性", "最近血肌酐线索", "hosp/labevents · "+r["labevent_id"], r["storetime"],
            f"{r['valuenum']} {r['valueuom']}。核实时间、肾功能和造影禁忌；此值不能单独给出肌酐清除率。")
    note_clues("CTPA 适用性",CONTRAST,signed+prior_notes,"造影剂过敏相关提及，需判定肯否",1)
    suspect_scans = [s for s in c["events"]["ct"] if s["tag"] in {"PE 检查意图","PE 线索待复核"}]
    if group == STRATA[2]:
        indication = "本次检得的胸部 CTA 适应证及协议或报告指向主动脉"
        disposition, reason = EXCLUDE, "本次检得的主动脉靶向检查不构成疑似 PE 决策点"
        question = "核对适应证与扫描协议；若另找到同次 PE 医嘱，按该医嘱重新筛查。"
    elif group == STRATA[1]:
        indication = "报告适应证明确提出评估 PE"
        disposition, reason = INSUFFICIENT, "PE 检查可定位，首次目标医嘱与直接路径仍待核"
        question = "从原始申请单确认首单时刻，并排查 ED、转院前或未关联的较早 D-dimer。"
    else:
        indication = ("同次有 PE 影像线索，D-dimer 本身意图待核" if suspect_scans else
                      "出院叙述同时提及 PE 与 D-dimer，须核对本次开单意图" if linked_dd_pe else
                      "出院记录提及 D-dimer，检查目的待核" if dd_context else "有 D-dimer 化验，PE 指征待核")
        disposition, reason = INSUFFICIENT, "D-dimer 的 PE 指征及首次目标医嘱待核"
        question = ("比较两类目标申请时间，确认哪一项首先因疑似 PE 开立。" if suspect_scans else
                    "核对首次 D-dimer 的申请原因，区分 PE、其他凝血评估或病程监测。")
    if "缺 HADM" in first["link"]:
        question += " 复核时间窗推定的就诊归属。"
    result = dict(candidate_id=c["candidate_id"], patient_key=subject, visit_key=v.key, entry=group,
                  stratum=c["stratum"], decision=disposition, reason=reason, intent=indication,
                  order="具名医嘱候选，需核意图" if exact else "尚无可唯一绑定的首次目标医嘱",
                  order_count=len(generic), exact_count=len(exact), cutoff=None, anchor=anchor,
                  anchor_type="化验 charttime" if first["kind"]=="dd" else "影像 charttime",
                  anchor_ref=("hosp/labevents · " if first["kind"]=="dd" else "note/radiology · ")+first["id"],
                  linkage=first["link"], history=history, question=question,
                  eligibility="成人；造影剂风险、严重肾损害及其他适用条件待核",
                  wells="7 项见证据索引，开单前总分未判定", evidence=evidence)
    return result


def main():
    pool, summary = discover()
    picked = select(pool)
    result = []
    for c in picked:
        with ZipFile(PACKS / f"patient-{c['sid']}.zip") as z:
            result.append(local_evidence(c,z))
    OUT.mkdir(parents=True, exist_ok=True)
    initial_path = OUT / "initial-screening.json"
    if initial_path.exists():
        keys = lambda batch: [(r["candidate_id"],r["patient_key"],r["visit_key"]) for r in batch]
        if keys(json.loads(initial_path.read_text())["records"]) != keys(result):
            raise ValueError("The sampled visits changed. Preserve the reviewed batch before starting a new one.")
    with (OUT / "sample.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["candidate_id","subject_id","visit_key"])
        w.writerows((r["candidate_id"],r["patient_key"],r["visit_key"]) for r in result)
    summary["selected"] = dict(Counter(r["entry"] for r in result))
    summary["dispositions"] = dict(Counter(r["decision"] for r in result))
    summary["named_orders_for_review"] = sum(r["exact_count"] > 0 for r in result)
    contents = json.dumps({"summary":summary,"records":result},ensure_ascii=False,indent=2)+"\n"
    (OUT / "screening.json").write_text(contents)
    if not initial_path.exists():
        initial_path.write_text(contents)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
