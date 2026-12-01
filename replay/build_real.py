"""Build the private, offline replay from the screened encounters and source ZIPs.

Run python3 -m replay.build_real from the project root. The published code contains
no patient rows. Only the ignored local_work/real-replay/cases.js gets case data.
"""

import csv
import json
import os
import re
import sys
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))
from screening import screen_candidates as screen

OUTPUT = ROOT / "local_work" / "real-replay" / "cases.js"
STATIONS = {"intake": "bed", "reread": "bed", "list": "records", "review": "records",
            "search": "records", "decision": "desk"}
VISIT_LINK = {"HADM 原始关联": "此条记录通过原表住院号关联到本次就诊。",
              "缺 HADM，同患者 ED/住院时间窗唯一": "此条记录缺少住院号，依据同一患者唯一匹配的急诊或住院时间窗归入本次就诊。"}
# exam_name is a catalogue field, but unknown free-form values should stay in the ZIP.
EXAM_WORDS = set("ABD ABDOMEN AND ANGIOGRAPHY C CHEST CONTRAST CORONARY CT CTA FILMS "
                 "NON O OF ONLY OUTSIDE PE PELVIS PULMONARY READ RECONS THORAX W WITH WITHOUT".split())
RESULT_NUMBER = re.compile(r"(?:[<>]=?\s*)?\d+(?:\.\d+)?", re.ASCII)


class InvalidInput(ValueError):
    """A non-patient-specific diagnostic safe to print to the console."""


def require(condition, message):
    if not condition:
        raise InvalidInput(message)


def indexed(rows):
    result = {}
    for row in rows:
        key = row["candidate_id"]
        require(re.fullmatch(r"S[0-9]{2}", key) and key not in result, "抽样别名无效或重复。")
        result[key] = row
    return result


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as src:
        return indexed(csv.DictReader(src))


def relative_time(clock, anchor):
    seconds = int((datetime.fromisoformat(clock) - datetime.fromisoformat(anchor)).total_seconds())
    if seconds == 0:
        return "观察锚点"
    minutes, seconds_left = divmod(abs(seconds), 60)
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    units = [(days, "天"), (hours, "小时"), (minutes, "分"), (seconds_left, "秒")]
    return "观察" + ("前 " if seconds < 0 else "后 ") + " ".join(f"{n} {unit}" for n, unit in units if n)


def catalogue_name(names):
    safe = []
    for label in names.split(" / "):
        label = " ".join(label.upper().split())
        if (len(label) <= 90 and re.fullmatch(r"[A-Z &,/().-]+", label)
                and set(re.findall(r"[A-Z]+", label)) <= EXAM_WORDS):
            safe.append(label)
    return " / ".join(dict.fromkeys(safe)) or "名称见本机影像目录"


def lab_result(row):
    value, units = row["value"].strip(), row["valueuom"].strip()
    if not value and not row["valuenum"]:
        return "源表没有可展示的结构化数值。", "无结构化数值"
    # Some non-numeric textual values have a numeric companion and/or comments
    # with limits. Never turn those into an exact measurement via valuenum.
    if RESULT_NUMBER.fullmatch(value) and len(value) <= 15 and units in {"ng/mL", "ng/mL FEU"}:
        number = value + " " + units
        return "D-dimer 结果字段记为 " + number + "。", number
    return "结果文本或单位需在本机原表核实其限定符，此处不转写为精确数值。", "结果限定待核"


class CaseReplay:
    def __init__(self, item):
        self.item = item
        self.aliases = {}
        self.dated = []
        self.undated = []
        self.reviews = []

    def source(self, key, name, text):
        if key not in self.aliases:
            self.aliases[key] = f"E{len(self.aliases) + 1:02d}"
        return {"id": self.aliases[key], "source": name, "text": text}

    def event(self, kind, activity, title, short, intent, finding, label, time_label, sources,
              clock=None, outcome="normal", medium=None, record_stage=None):
        event = {"kind": kind, "activity": activity, "station": STATIONS[activity], "outcome": outcome,
                 "title": title, "shortLabel": short, "intent": intent, "finding": finding,
                 "evidenceLabel": label, "timeLabel": time_label,
                 "time": relative_time(clock, self.item["anchor"]) if clock else None, "sources": sources}
        if medium:
            event["medium"] = medium
            event["recordStage"] = record_stage
        if clock:
            self.dated.append((clock, event))
        elif kind == "record":
            self.undated.append(event)
        else:
            self.reviews.append(event)

    def encounter_start(self, visit):
        times = [(visit.start, "本次住院登记", "hosp/admissions.admittime")] if visit.hadm else []
        if visit.registration:
            times.append((visit.registration[0], "急诊登记", "hosp/admissions.edregtime"))
        times.extend((e["intime"], "急诊就诊开始", "ed/edstays.intime") for e in visit.ed)
        clock, label, source_name = min(times, key=lambda t: t[0])
        note = "这是本例相互关联的急诊或住院记录中最早的起始时刻。临床首次怀疑 PE 的时间仍待核查。"
        self.event("record", "intake", "核对本次就诊起点", "就诊登记", "明确本次筛查关联的就诊时间窗。",
                   label + "。此时未确定首次目标医嘱。", label, "就诊起点",
                   [self.source("arrival", source_name, note)], clock)

    def heart_rate(self):
        for e in self.item["evidence"]:
            if e["topic"] != "心率 >100 次/分" or " · " not in e["ref"]:
                continue
            table = e["ref"].split(" · ", 1)[0]
            match = re.search(r"心率 (\d+(?:\.\d+)?) 次/分", e["detail"])
            require(match and table in {"ed/vitalsign", "ed/triage", "icu/chartevents"}, "心率证据格式有变化。")
            clock_type = {"ed/vitalsign": "急诊记录时刻（charttime）", "ed/triage": "分诊记录无时刻",
                          "icu/chartevents": "监护记录入库（storetime）"}[table]
            number = match[1] + " 次/分"
            note = f"源表心率为 {number}。首次目标医嘱未知，开单前可见性待核。"
            self.event("record", "reread", "查看已有心率记录", "查看心率", "查阅能定位的结构化生命体征。",
                       note, number, clock_type, [self.source(e["ref"], table, note)], e["clock"] or None)

    def labs(self, archived, events):
        keys = {e["id"]: e for e in events}
        count = 0
        for row in screen.rows(archived, "hosp/labevents"):
            key = row["labevent_id"]
            if key not in keys:
                continue
            require(row["subject_id"] == self.item["patient_key"], "化验归属不一致。")
            e = keys[key]
            ref = ("lab", key)
            arrival = "源表存在 D-dimer 化验行。charttime 标记样本记录时间，不能据此确定开单时刻。"
            arrival += VISIT_LINK[e["link"]]
            self.event("record", "reread", "定位 D-dimer 化验记录", "化验记录", "辨认与本次就诊关联的化验项目。",
                       arrival, "D-dimer 项目", "化验样本记录（charttime）",
                       [self.source(ref, "hosp/labevents · charttime", arrival)], e["time"],
                       medium="lab", record_stage="observation")
            result, label = lab_result(row)
            if e["stored"] and e["stored"] >= e["time"]:
                self.event("record", "reread", "核对入库的化验结果", "化验入库", "从入库时间区分结果与样本记录。",
                           result, label, "化验结果入库（storetime）",
                           [self.source(ref, "hosp/labevents · value / valueuom", result)], e["stored"],
                           medium="lab", record_stage="report")
            else:
                note = result + " 源表缺少可排序的有效入库时刻，结果当时是否可见仍未知。"
                self.event("record", "reread", "核查缺少入库时刻的化验行", "核对缺时", "单列无法按入库时刻排序的资料。",
                           note, "入库时间待核", "结果入库时序未知",
                           [self.source(ref, "hosp/labevents · storetime / value", note)],
                           medium="lab", record_stage="report")
            count += 1
        require(count == len(keys), "化验行回查不完整。")

    def imaging(self, events):
        meanings = {"PE 检查意图": "报告所列检查目的明确涉及排查肺栓塞。",
                    "PE 线索待复核": "报告或扫描方案存在肺栓塞检查线索，具体意图仍待人工复核。",
                    "主动脉靶向": "报告中的适应证和扫描描述支持主动脉靶向检查。",
                    "胸部 CTA 意图未定": "源表有胸部 CTA 记录，报告中的检查意图仍待核实。"}
        for e in events:
            ref = ("rad", e["id"])
            timing = "影像源表有该次检查的 charttime。这里仅定位检查记录，尚不能确定申请时间或临床人员当时已看到报告。"
            timing += VISIT_LINK[e["link"]]
            self.event("record", "reread", "定位胸部影像记录", "影像记录", "确认检索到的影像事件时间。",
                       timing, "影像记录已定位", "影像记录时刻（charttime）",
                       [self.source(ref, "note/radiology · charttime", timing)], e["time"],
                       medium="imaging", record_stage="observation")
            label = catalogue_name(e["exam"])
            finding = f"目录名称为 {label}。" + meanings[e["tag"]]
            clock = e["stored"] if e["stored"] and e["stored"] >= e["time"] else None
            self.event("record", "reread", "阅读已记录的影像检查目的", "阅影像报告",
                       "结合检查目录和报告适应证，区分疑似 PE 检查和其他胸部 CTA。", finding,
                       e["tag"], "影像报告入库（storetime）" if clock else "报告入库时序未知",
                       [self.source(ref, "note/radiology_detail · exam_name", "目录记录：" + label),
                        self.source(("intent", e["id"]), "note/radiology · 适应证 / 扫描描述", meanings[e["tag"]])],
                       clock, medium="imaging", record_stage="report")

    def review(self):
        r = self.item
        history_sources = []
        for e in r["evidence"]:
            if e["topic"] != "既往 DVT/PE" or " · " not in e["ref"]:
                continue
            table = e["ref"].split(" · ", 1)[0]
            require(table in {"hosp/diagnoses_icd", "note/discharge", "note/radiology"},
                    "既往病史来源未识别。")
            when = relative_time(e["clock"], r["anchor"])
            description = ("既往就诊存在相关编码线索。所示时间为该次住院出院时刻，编码录入时间未知。"
                           if table == "hosp/diagnoses_icd" else
                           "既往报告或小结留有相关文字线索。所示时间为文档入库时刻，肯否、部位和时态仍须复核。")
            history_sources.append(self.source(e["ref"], table, when + "。" + description))
        history = ("既往资料中定位到 " + str(len(history_sources)) + " 处编码或文本线索，仍须核实是否确曾患过 DVT/PE。"
                   if history_sources else "现有材料中未定位到可用的既往 DVT/PE 线索，病史仍未知。")
        self.event("review", "search", "回查既往血栓病史", "回查既往史", "审阅观察事件前已结束的既往就诊。",
                   history, r["history"], "回顾性阅档", history_sources, outcome="found" if history_sources else "empty")

        count = r["order_count"]
        order_sources = []
        for e in r["evidence"]:
            if e["topic"] == "医嘱候查" and e["ref"].startswith("hosp/poe · "):
                when = relative_time(e["clock"], r["anchor"])
                order_sources.append(self.source(e["ref"], "hosp/poe · ordertime", when + "。同类通用医嘱，无法唯一绑定本次目标检查。"))
        finding = f"观察锚点前（含同刻）有 {count} 条同类通用新医嘱。现有字段无法唯一核实首次因疑似 PE 开立的目标医嘱。"
        self.event("review", "list", "回查首次目标医嘱", "核对医嘱", "比较可关联的医嘱及其详情。",
                   finding, "首单时刻未知", "回顾性阅档", order_sources, outcome="normal" if count else "empty")
        # Only program-authored screening summaries are exported. Individual note
        # passages, provider keys, clinical identifiers and absolute dates stay local to the source.
        conclusion_sources = [self.source("consensus", "筛查台账 · 技术共识", r["intent"] + "。" + r["reason"] + "。")]
        for e in r["evidence"]:
            if e["state"] == "最近血肌酐线索":
                measured = re.match(r"^(\d+(?:\.\d+)?)\s+(mg/dL)。", e["detail"], re.I)
                value = measured[1] + " " + measured[2] if measured else "数值及单位待核对原表"
                when = relative_time(e["clock"], r["anchor"])
                note = f"同患者最近的血肌酐记录为 {value}，入库于{when}。检索可涵盖更早就诊；单值不能确定肌酐清除率或造影适用性。"
                conclusion_sources.append(self.source(e["ref"], "hosp/labevents · 血肌酐 / storetime", note))
        self.event("review", "decision", "查看独立技术筛查共识", "筛查结论", "核对两轮技术筛查意见和人工待核事项。",
                   r["reason"] + "。首次目标医嘱时刻未知，开单前 Wells 总分无法可靠重建。" + r["question"],
                   r["decision"], "技术审核结论",
                   conclusion_sources)

    def payload(self):
        # For tied source timestamps the display order carries no claim about
        # which clinical action occurred first; record insertion order breaks ties.
        dated = [event for _, event in sorted(self.dated, key=lambda pair: pair[0])]
        return {"id": self.item["candidate_id"], "pathway": self.item["entry"],
                "disposition": self.item["decision"], "events": dated + self.undated + self.reviews}


def build_cases():
    primary = indexed(json.loads((screen.OUT / "screening.json").read_text(encoding="utf-8"))["records"])
    blind = read_csv(screen.OUT / "sample.csv")
    independent = read_csv(screen.OUT / "independent_review.csv")
    require(len(primary) == 18 and primary.keys() == blind.keys() == independent.keys(),
            "筛查、抽样及独立意见的候选名单不一致。")
    result = []
    for ident in sorted(primary):
        r = primary[ident]
        patient, visit_key = r["patient_key"], r["visit_key"]
        require((patient, visit_key) == (blind[ident]["subject_id"], blind[ident]["visit_key"])
                and patient.isdecimal(), "抽样清单与病例归属不一致。")
        second = independent[ident]
        require((r["entry"], r["decision"]) == (second["independent_group"], second["independent_disposition"]),
                "两轮筛查意见未达共识。")
        require(not r["cutoff"] and r["exact_count"] == 0 and r["decision"] in {screen.INSUFFICIENT, screen.EXCLUDE},
                "首单或纳入状态已变化；请复核本版回放对决策边界的处理。")
        with ZipFile(screen.PACKS / ("patient-" + patient + ".zip")) as archive:
            visits = screen.visits_for(archive)
            events = screen.events_for(archive, visits, Counter())[visit_key]
            group, stratum, first = screen.group_events(events)
            rebuilt = screen.local_evidence({"sid": patient, "visit": visit_key, "group": group, "stratum": stratum,
                                             "first": first, "events": events, "candidate_id": ident}, archive)
            require(rebuilt == r, "按原 ZIP 重提的证据与留存筛查材料不一致。")
            case = CaseReplay(rebuilt)
            case.encounter_start(visits[visit_key])
            case.heart_rate()
            case.labs(archive, events["dd"])
            case.imaging(events["ct"])
            case.review()
            result.append(case.payload())
    return result


def main():
    try:
        cases = build_cases()
        data = json.dumps({"version": 1, "cases": cases}, ensure_ascii=False, separators=(",", ":"))
        OUTPUT.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, filename = tempfile.mkstemp(dir=OUTPUT.parent)
        temporary = Path(filename)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write("window.EHR_REAL_REPLAYS = " + data + ";\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary, OUTPUT)
        finally:
            temporary.unlink(missing_ok=True)
        print(f"本机真实回放已生成：{len(cases)} 次就诊，{sum(len(c['events']) for c in cases)} 个记录与阅档步骤。")
    except InvalidInput as exc:
        raise SystemExit(str(exc)) from None
    except (OSError, LookupError, ValueError, TypeError, BadZipFile, EOFError, csv.Error) as exc:
        # Do not put filenames containing patient keys or raw records in a traceback.
        raise SystemExit(f"无法重建真实回放（{type(exc).__name__}）。请检查原始病例包及本机技术筛查文件。") from None


if __name__ == "__main__":
    main()
