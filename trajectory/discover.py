"""High-recall VTE decision proposals, not diagnoses or benchmark ground truth."""
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from .store import connect, records, ready

VTE = re.compile(r'\b(?:PE|DVT|VTE|CTPA)\b|pulmonary\s+(?:thrombo)?embol\w*|deep\s+(?:vein|venous)\s+thrombo\w*',re.I)
VTE_CODE = re.compile(r'^(?:I26|I824|I825|Z86711|Z86718|4151|4534|4535|V1251|V1255)')
ANTICOAG = re.compile(r'\b(?:heparin|enoxaparin|dalteparin|fondaparinux|warfarin|coumadin|apixaban|rivaroxaban|dabigatran|edoxaban|argatroban|bivalirudin)\b',re.I)
SAFETY = re.compile(r'bleed\w*|ha?emorrhag\w*|renal\s+(?:failure|impairment)|kidney\s+(?:failure|disease)|thrombocytopen\w*|heparin.induced|antiphospholipid|metastatic|chemotherapy',re.I)
REVIEW = re.compile(r'(?:continu\w*|stop\w*|resum\w*|restart\w*|switch\w*|hold|held|discontinu\w*).{0,65}(?:anticoag\w*|warfarin|coumadin|heparin|apixaban|rivaroxaban)|(?:anticoag\w*|warfarin|coumadin).{0,65}(?:month|indefinit|lifelong|duration)',re.I|re.S)
FAMILIES = {
 'diagnostic_strategy': {'question':'当前是否需要进一步 VTE 检查，检查路径及影像适用性如何？','guidance':['NG158-1.1.17-T2','NG158-1.1.18','NG158-1.1.21'],'history':'既往 DVT/PE、既往影像、造影风险和其他诊断是否改变检查分支'},
 'anticoagulation_selection': {'question':'若本次 VTE 治疗指征成立，应如何选择或调整抗凝方案？','guidance':['NG158-1.3.5','NG158-1.3.13','NG158-1.3.17'],'history':'既往治疗、肾功能、肿瘤、相互作用和出血史是否改变方案'},
 'anticoagulation_safety_review': {'question':'本次抗凝决策是否需因风险或既往治疗情况重新评估？','guidance':['NG158-1.3.13','NG158-1.3.17'],'history':'既往出血、肾功能演变和治疗不良反应是否改变适用性'},
 'duration_or_resumption_review': {'question':'是否需要评估继续、停止、恢复或改变抗凝及疗程？','guidance':['NG158-1.4.1'],'history':'既往 VTE 是否诱发、复发情况、疗程和风险变化是否改变长期方案'},
}
SCAN = {'note/discharge','note/radiology','ed/triage','ed/diagnosis','hosp/diagnoses_icd',
        'hosp/prescriptions','hosp/pharmacy','hosp/poe'}

def text_of(row):
    p=row['payload']
    return ' '.join(str(p.get(k,'')) for k in ['text','chiefcomplaint','icd_title','drug','medication','order_subtype'])

def propose(patient, rows):
    contexts=defaultdict(list)
    for row in rows:
        if row['visit']:
            contexts[row['visit']].append(row)
    proposals=[]
    for visit, current in sorted(contexts.items()):
        clues=[r for r in current if VTE.search(text_of(r)) or VTE_CODE.match(r['payload'].get('icd_code','').replace('.',''))]
        if not clues:
            continue
        drugs=[r for r in current if ANTICOAG.search(text_of(r))]
        safety=[r for r in current if SAFETY.search(text_of(r))]
        reviews=[r for r in current if REVIEW.search(text_of(r))]
        groups={'diagnostic_strategy':[r for r in clues if r['source'] in {'note/radiology','ed/triage','hosp/poe'}]}
        if drugs: groups['anticoagulation_selection']=drugs
        if drugs and safety: groups['anticoagulation_safety_review']=drugs
        if reviews: groups['duration_or_resumption_review']=reviews
        for family, triggers in groups.items():
            if not triggers: continue
            # Propose one representative anchor per visit/family. Never infer that
            # this is the first disease-specific order or an actual decision time.
            trigger=min(triggers,key=lambda r:(r['event_at'] is None,r['event_at'] or '',r['id']))
            cutoff=trigger['event_at']
            prior=[r for r in rows if r['visit'] and r['visit']!=visit and cutoff and r['available_at'] and r['event_at']
                   and r['available_at']<cutoff and r['event_at']<cutoff and (VTE.search(text_of(r)) or SAFETY.search(text_of(r)) or ANTICOAG.search(text_of(r)))]
            # These are leads including negated/uncertain text, not confirmed history.
            prior.sort(key=lambda r:(r['available_at'],r['id']),reverse=True)
            ident='DP-'+hashlib.sha256(f'{patient}|{visit}|{family}|{trigger["id"]}'.encode()).hexdigest()[:16]
            proposals.append(dict(candidate_id=ident,patient=patient,visit=visit,disease_group='VTE/PE',
                decision_family=family,status='proposed',question=FAMILIES[family]['question'],
                proposed_cutoff=cutoff,cutoff_status='unverified_event_proxy' if cutoff else 'missing',
                trigger_ids=[trigger['id']],context_ids=list(dict.fromkeys(r['id'] for r in clues+safety))[:40],
                history_lead_ids=[r['id'] for r in prior[:20]],history_leads_total=len(prior),
                history_hypothesis=FAMILIES[family]['history'],guideline_ids=FAMILIES[family]['guidance'],
                reference_decision=None,review_required=['VTE 词语和编码可能是否认、待排或其他部位；核实疾病及适应证',
                  '核实真实决策时间，并逐条核查当时可见信息','治疗可能用于房颤或预防；不得自动当作 VTE 治疗',
                  '核实历史线索及指南是否确实改变分支；不适用者排除','两位审阅人独立核验参考答案和共识']))
    return proposals

def discover(database, output):
    output=Path(output); output.parent.mkdir(parents=True,exist_ok=True)
    counts=Counter(); total=0
    with connect(database) as db, output.open('w',encoding='utf-8') as stream:
        ready(db)
        for p, in db.execute('SELECT patient FROM patients ORDER BY patient'):
            bank=[]
            for table in sorted(SCAN): bank.extend(records(db,p,source=table))
            for proposal in propose(p,bank):
                stream.write(json.dumps(proposal,ensure_ascii=False)+'\n')
                counts[proposal['decision_family']]+=1;total+=1
    summary={'candidates':total,'families':dict(counts),'status':'proposals_only','reference_answers':0}
    output.with_suffix('.summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
    return summary
