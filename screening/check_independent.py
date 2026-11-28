"""Technical source review driven only by the blinded list of keys.

Recalculate links to all source visits, enumerate the two test families,
inspect indication separately from result and look through every eligible
provider order. The only console output is a distribution of categories.
"""
import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "local_work" / "screening"
INPUT = ROOT / "reviewer_03" / "patient_packages"
SAMPLE = HERE / "sample.csv"
OUT = HERE / "independent_review.csv"


def records(z, section):
    with gzip.open(z.open(section + ".csv.gz"), "rt", newline="") as f:
        yield from csv.DictReader(f)


def clean(s):
    return " ".join(s.split())


def dt(s):
    return datetime.fromisoformat(s)


def visits(z):
    """Keep inpatient and ED intervals independent (no union over unsampled gaps)."""
    bounds = defaultdict(list)
    for r in records(z, "hosp/admissions"):
        label = r["hadm_id"]
        bounds[label].append((r["admittime"], r["dischtime"], "住院"))
        if r["edregtime"] and r["edouttime"]:
            bounds[label].append((r["edregtime"], r["edouttime"], "入院登记 ED"))
    for r in records(z, "ed/edstays"):
        label = r["hadm_id"] or "ED-" + r["stay_id"]
        bounds[label].append((r["intime"], r["outtime"], "edstays"))
    return bounds


def attribute(r, at, windows):
    if r["hadm_id"]:
        return r["hadm_id"], "原 HADM"
    matched = {k for k, spans in windows.items() if any(a <= at < b for a, b, _ in spans)}
    return (next(iter(matched)), "唯一时间窗") if len(matched) == 1 else (None, "待查未归属")


def parts(text):
    """Keep known sections separate; only clinical history/question may show intent."""
    heading = re.compile(
        r"\b(?:(clinical (?:history|indication|information|question))|"
        r"(requested by|reason for (?:this |the )?(?:study|exam(?:ination)?)|"
        r"indications?|history|question|protocol|technique|comparison|findings|impression|"
        r"conclusion|exam(?:ination)?))\s*:", re.I)
    hits = list(heading.finditer(text))
    out = defaultdict(list)
    for i, hit in enumerate(hits):
        end = hits[i + 1].start() if i + 1 < len(hits) else len(text)
        name = (hit.group(1) or hit.group(2)).lower()
        out[name].append(clean(text[hit.end():end]))
    return out


EMB = re.compile(r"\b(?:pulmonary\s+(?:thrombo)?embol\w*|PEs?)\b", re.I)
DIMER = re.compile(r"\bd\s*[-‐‑–]?\s*dimers?\b", re.I)
AORT = re.compile(r"\b(?:aort\w*|(?:T|E)VAR|TAVR|dissect\w*|aneurysm\w*|endoleak)\b", re.I)
ANGIO = re.compile(r"\b(?:CTPA|CTPA protocol|PE protocol|pulmonary(?:\s+CT)?\s+angio\w*|"
                   r"pulmonary\s+arter(?:y|ies|ial)\s+(?:phase|protocol)|"
                   r"(?:opacifi\w*|tim(?:e|ing|ed)|bolus)[^.;]{0,45}pulmonary arter\w+)\b", re.I)


def ct_reviews(z, visit, windows):
    catalog = defaultdict(list)
    for r in records(z, "note/radiology_detail"):
        if r["field_name"] == "exam_name":
            catalog[r["note_id"]].append(clean(r["field_value"]))
    findings = []
    for r in records(z, "note/radiology"):
        if r["note_type"] != "RR":
            continue
        who, link = attribute(r, r["charttime"], windows)
        if who != visit:
            continue
        names = "; ".join(catalog[r["note_id"]])
        chest = re.search(r"\b(?:CT[A]?\s+(?:OF\s+THE\s+)?(?:CHEST|THORAX)|CTPA)\b", names, re.I)
        if not chest:
            continue
        ps = parts(r["text"])
        reason = "\n".join(s for k, vv in ps.items() if ("history" in k or "indication" in k or
                                                          "question" in k or "reason" in k or "information" in k) for s in vv)
        tech = " ".join(s for k in ("technique","protocol","exam","examination") for s in ps[k])
        acquisition = ANGIO.search(tech)
        is_cta = bool(re.search(r"CTA\b|CTPA\b", names, re.I)) or bool(acquisition and "W/O CONTRAST" not in names)
        if not is_cta:
            continue
        # An explicitly stated diagnostic question is stronger than a mention of PE.
        pos = EMB.search(reason)
        language = re.compile(r"(?:r/o|rule\s+out|ruleout|e/?val\w*\s+(?:f(?:or)?|for)?|assess\w*|"
                              r"suspi\w*|suspec\w*|exclud\w*|concern\w*|possib\w*|probab\w*|"
                              r"question|risk (?:of|for)|looking for|\?)", re.I)
        directed = False
        for mention in EMB.finditer(reason):
            before = re.split(r"[.;!\n]", reason[:mention.start()])[-1][-85:]
            directed |= bool(language.search(before) or re.match(r"\s*\?", reason[mention.end():]))
        targeted_aorta = AORT.search(reason) and AORT.search(" ".join(ps["impression"]) + " " + tech)
        if directed:
            tag = "PE 问题"
        elif targeted_aorta and not pos:
            tag = "主动脉问题"
        elif pos or acquisition:
            tag = "肺动脉检查线索"
        else:
            tag = "胸部 CTA 未定"
        findings.append({"tag":tag,"link":link,"time":r["charttime"],"at":r["storetime"],"id":r["note_id"],
                         "dd":bool(DIMER.search(reason)),"aorta":bool(targeted_aorta),"pe_words":bool(pos),
                         "protocol":bool(acquisition), "details":names})
    return sorted(findings, key=lambda x:(x["time"],x["id"]))


def second_read(candidate):
    key = candidate["visit_key"]
    with ZipFile(INPUT / ("patient-" + candidate["subject_id"] + ".zip")) as z:
        ws = visits(z)
        spans = ws[key]
        start = min(a for a,b,_ in spans if a)
        end = max(b for a,b,_ in spans if b)
        dd_ids = {r["itemid"] for r in records(z,"hosp/d_labitems") if DIMER.fullmatch(r["label"].strip())}
        tests, near = [], []
        for r in records(z,"hosp/labevents"):
            if r["itemid"] not in dd_ids:
                continue
            who, link = attribute(r, r["charttime"], ws)
            if who == key:
                tests.append((r["charttime"],r["labevent_id"],link))
            elif not who and dt(start) - timedelta(days=1) <= dt(r["charttime"]) < dt(start):
                near.append(r["labevent_id"])
        tests.sort()
        exams = ct_reviews(z,key,ws)
        pulmonary = [e for e in exams if e["tag"] in {"PE 问题","肺动脉检查线索"}]
        target_img = pulmonary[0] if pulmonary else None
        dd_first = bool(tests and (not target_img or tests[0][0] < target_img["time"]))
        grouped = ("D-dimer" if dd_first else
                   "疑似直接 CTPA" if target_img and target_img["tag"] == "PE 问题" else
                   "胸部 CTA 排假阳性" if exams and all(e["tag"] == "主动脉问题" for e in exams) and not tests else "路径待核")
        anchor = tests[0][0] if dd_first else (target_img or exams[0])["time"] if exams else tests[0][0]
        # Check every available field of every *new* relevant order across the
        # entire encounter, including unassigned records and times after the anchor.
        det = defaultdict(list)
        for r in records(z,"hosp/poe_detail"):
            det[r["poe_id"]].append((r["field_name"],r["field_value"]))
        named, generic = [], []
        for r in records(z,"hosp/poe"):
            if r["order_type"] not in ("Lab","Radiology") or r["transaction_type"].lower()!="new":
                continue
            who, linkage = attribute(r, r["ordertime"], ws)
            if who != key:
                continue
            label = " ".join([r["order_subtype"]]+[val for fld,val in det[r["poe_id"]] if fld.lower()!="indication"])
            if DIMER.search(label) or ANGIO.search(label) or re.search(r"\bCTA\s+CHEST\b", label, re.I):
                named.append((r["poe_id"],r["ordertime"],label))
            if start <= r["ordertime"] <= anchor:
                relevant = (r["order_type"]=="Lab" if dd_first else
                            r["order_type"]=="Radiology" and re.search(r"CT Scan|Angio",r["order_subtype"],re.I))
                if relevant:
                    generic.append((r["poe_id"],r["ordertime"],linkage))
        previous = {r["hadm_id"] for r in records(z,"hosp/admissions") if r["dischtime"] < start and r["hadm_id"]!=key}
        priors = [r for r in records(z,"hosp/diagnoses_icd") if r["hadm_id"] in previous and re.match(
            r"^(4151|4534|4535|I26|I824|I825|Z86711|Z86718|V1251|V1255)",r["icd_code"].strip().replace(".",""))]
        contextual = []
        for r in records(z, "note/discharge"):
            if r["hadm_id"] != key:
                continue
            blurb = clean(r["text"])
            if DIMER.search(blurb):
                contextual.append((r["note_id"], bool(re.search(
                    r"(?i)(?:d[- ]?dimer.{0,160}?(?:pulmonary embol|\bPE\b|CTPA)|(?:pulmonary embol|\bPE\b|CTPA).{0,160}?d[- ]?dimer)",blurb))))
        source = (["hosp/labevents.csv.gz#labevent_id="+t[1] for t in tests] +
                  ["note/radiology.csv.gz + radiology_detail#note_id="+e["id"] for e in exams])
        source += ["hosp/poe#poe_id="+r[0] for r in sorted(generic, key=lambda x:x[1],reverse=True)[:2]]
        source += ["note/discharge#note_id="+r[0] for r in contextual]
        if priors:
            p=priors[-1]
            source.append("hosp/diagnoses_icd#hadm_id,seq_num="+p["hadm_id"]+","+p["seq_num"])
        if near:
            source.extend("邻近窗外待定 hosp/labevents#"+n for n in near[:2])
        flag = "排除" if grouped=="胸部 CTA 排假阳性" else "证据不足"
        if grouped=="胸部 CTA 排假阳性":
            why="逐份结合报告申请目的、扫描方法及影像目录，合并观察范围内均为主动脉评估，未找到 PE 诊断检查依据。"
            todo="人工排查同次另有 PE 检查或转诊材料；如有新记录请重开候选。"
        elif dd_first:
            why="先见可关联 D-dimer 化验。"+("其后有肺动脉检查线索。" if pulmonary else "该就诊未见满足肺动脉筛选条件的可定位扫描。")
            todo="取原始申请及同期病程核实 D-dimer 为疑似 PE 所开、首次时间及 Wells 证据。"
        elif target_img:
            why="胸部造影报告有"+target_img["tag"]+"，按已关联记录未找到更早的 D-dimer 采样。"
            todo="核查首份影像申请、入 ED 前和外院 D-dimer、造影禁忌及七项 Wells。"
        else:
            why="存在目标检查检索信号，实际请求和次序需核实。"
            todo="复读适应证、成像技术与对应检查申请。"
        if any(t[2]=="唯一时间窗" for t in tests) or any(e["link"]=="唯一时间窗" for e in exams):
            todo+=" 存在缺 HADM 记录，须复查就诊归属。"
        if near:
            todo+=" 就诊前一日还有未关联化验，核查转诊背景。"
        if contextual:
            todo+=" 出院小结含回顾性 D-dimer 线索，区分本次和历史信息。"
        if any(e["dd"] for e in pulmonary):
            todo+=" 影像适应证提及 D-dimer，直接检查假设须重新核实。"
        if tests and target_img and tests[0][0]==target_img["time"]:
            todo+=" 两类观察时间相同，无法据此确定先后。"
        why += f" 检索到锚点以前及同刻同类通用新医嘱 {len(generic)} 条、整次具名目标候选医嘱 {len(named)} 条。"
        why += " 既往诊断编码有 VTE 检索线索。" if priors else " 既往 VTE 未获编码线索，仍为未知。"
        return {"candidate_id":candidate["candidate_id"],"independent_group":grouped,
                "independent_disposition":flag,"source_ref":"\n".join(source),"rationale":why,"manual_query":todo}, {
                    "named":len(named),"blank_hadm":any(t[2]=="唯一时间窗" for t in tests) or any(e["link"]=="唯一时间窗" for e in exams),
                    "near_unlinked":bool(near),"post_dc_dimer":bool(contextual),"direct_discharge_dd":grouped=="疑似直接 CTPA" and bool(contextual),
                    "direct_protocol":grouped=="疑似直接 CTPA" and target_img["protocol"],
                    "direct_prior_dimer_mention":grouped=="疑似直接 CTPA" and any(e["dd"] for e in pulmonary),
                    "generic":len(generic),"first_source":tests[0][1] if dd_first else (target_img or exams[0])["id"],
                    "direct_discharge_both_terms":grouped=="疑似直接 CTPA" and any(p[1] for p in contextual)}


def main():
    with SAMPLE.open() as f:
        sample = list(csv.DictReader(f))
    public, controls = [], []
    for s in sample:
        adjudication,stats=second_read(s)
        public.append(adjudication)
        controls.append({"candidate_id":s["candidate_id"],**stats})
    with OUT.open("w",newline="") as f:
        wr=csv.DictWriter(f,fieldnames=list(public[0]))
        wr.writeheader()
        wr.writerows(public)
    (HERE / "independent_controls.json").write_text(json.dumps(controls,ensure_ascii=False,indent=2))
    print("Independent categories",dict(Counter(r["independent_group"] for r in public)))
    print("Independent disposition",dict(Counter(r["independent_disposition"] for r in public)))
    for field in ("named","blank_hadm","near_unlinked","direct_discharge_dd","direct_protocol","direct_prior_dimer_mention","direct_discharge_both_terms"):
        print(field,sum(int(r[field]) for r in controls))


if __name__=="__main__":
    main()
