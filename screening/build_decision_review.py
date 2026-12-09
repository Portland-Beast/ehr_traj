"""Build private technical review packets from the all-candidate audit and archived traces."""
import json
import sqlite3
from collections import Counter
from contextlib import closing
from zipfile import ZipFile

from guidance.pe_wells import REGISTRY, score_bounds
from screening import screen_candidates as source
from screening.reassess_pe import OUT

# Run bindings and excerpt offsets are private review data, not source code.
PILOT_CONFIG = OUT / 'pilot-review-config.json'


def load_pilots(path=PILOT_CONFIG):
    if not path.is_file():
        raise ValueError('Restore the authorized local pilot-review-config.json before building review packets')
    pilots = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(pilots, dict) or not pilots:
        raise ValueError('invalid local pilot review configuration')
    for slot, (prefix, annotations) in pilots.items():
        if not isinstance(slot, str) or not isinstance(prefix, str) or not prefix or not annotations:
            raise ValueError('invalid local pilot binding')
        for criterion, (state, evidence, start, end) in annotations.items():
            if (criterion not in REGISTRY['criteria'] or state not in ('yes','no','unknown')
                    or not isinstance(evidence, str) or not isinstance(start, int)
                    or not isinstance(end, int) or not 0 <= start < end):
                raise ValueError('invalid local pilot evidence')
    return pilots


def trace_evidence(db, slot, pilots=None):
    prefix, annotations = (pilots if pilots is not None else load_pilots())[slot]
    run_id, = [r[0] for r in db.execute("SELECT id FROM runs WHERE case_id=? AND id LIKE ?", (slot,prefix+'%'))]
    details = [json.loads(r[0])['result'] for r in db.execute(
        "SELECT data FROM events WHERE run_id=? AND tool='read_record' AND type='call_returned' ORDER BY seq", (run_id,))]
    items = {k: {'state':'unknown'} for k in REGISTRY['criteria']}
    for key,(state,eid,start,end) in annotations.items():
        chunk = next(r for r in details if r['record']['evidence_id']==eid and
                     r['offset'] <= start < end <= r['offset']+len(r['record']['text']))
        record = chunk['record']
        items[key] = dict(state=state, evidence_id=eid, start=start, end=end,
                          excerpt=record['text'][start-chunk['offset']:end-chunk['offset']],
                          event_at=record['event_at'], projected_available_at=record['available_at'])
    return run_id, items


def build():
    pilots = load_pilots()
    candidates = json.loads((OUT/'candidates.json').read_text())
    screen = json.loads((source.OUT/'screening.json').read_text())['records']
    slots = {(r['patient_key'],r['visit_key']): r['candidate_id'] for r in screen}
    records = []
    with closing(sqlite3.connect((source.ROOT/'local_work/live/runs.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        for row in candidates:
            slot = slots.get((row['patient'],row['visit']),row['candidate_id'])
            packet = dict(candidate_id=row['candidate_id'], slot=slot, pathway=row['pathway'],
                          triage_status='unmatched', status=row['status'], projection_valid=row['projection_valid'],
                          proxy_boundary=row['boundary'], verified_first_order=None, reference_choice=None,
                          source_evidence=row['evidence'], gaps=row['gaps'])
            with ZipFile(source.PACKS / ('patient-'+row['patient']+'.zip')) as archive:
                visit = source.visits_for(archive)[row['visit']]
                starts = {e['stay_id']:e['intime'] for e in visit.ed}
                triage = [r for r in source.rows(archive,'ed/triage') if r['stay_id'] in starts]
                if triage:
                    packet['triage_status']='unknown_release'
                boundary=row['boundary'].replace('T',' ')
                visible=[r for r in triage if row['projection_valid'] and starts[r['stay_id']] and starts[r['stay_id']] < boundary]
                packet['arrival_assumption_visible']=bool(visible)
                if slot in pilots:
                    run,items=trace_evidence(db,slot,pilots)
                    timed=[dict(at=r['charttime'],value=r['heartrate']) for r in source.rows(archive,'ed/vitalsign')
                           if r['stay_id'] in starts and r['charttime'] and r['charttime'] < boundary and r['heartrate']]
                    packet.update(trace_run=run,wells_items=items,hr_observations=sorted(timed,key=lambda r:r['at']),
                                  assumed_triage_hr=[r['heartrate'] for r in visible if r['heartrate']],
                                  ctpa_eligible='unknown',in_population='unknown')
                    bounds={}
                    for policy in ('strict','triage_arrival'):
                        states={k:v['state'] for k,v in items.items()}
                        if policy=='triage_arrival' and visible and not timed and all(r['heartrate'] and float(r['heartrate'])>100 for r in visible):
                            states['tachycardia']='yes'
                        bounds[policy]=score_bounds(states)
                    packet['score_ranges']=bounds
            records.append(packet)
    if len(pilots) != sum('trace_run' in r for r in records):
        raise ValueError('pilot assignments changed')
    result=dict(version=1,records=records,counts=dict(Counter(r['status'] for r in records)))
    path=OUT/'decision-packets.json'
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(result,ensure_ascii=False,indent=2));temp.chmod(0o600);temp.replace(path)
    for seat in ('A', 'B'):
        form = OUT / ('independent-review-' + seat + '.jsonl')
        # Never overwrite an independent review or expose another reviewer's answers.
        if not form.exists():
            with form.open('x', encoding='utf-8') as file:
                for p in records:
                    blank = dict(candidate_id=p['candidate_id'], reviewer=None, verified_first_order=None,
                                 order_source=None, time_policy='strict', in_population=None, ctpa_eligible=None,
                                 eligibility_sources=[], wells_items={k:{'state':None,'sources':[]} for k in REGISTRY['criteria']},
                                 reference_choice=None, disposition=None)
                    file.write(json.dumps(blank,ensure_ascii=False)+'\n')
            form.chmod(0o600)
    print(len(records),'packets;',sum(r['arrival_assumption_visible'] for r in records),'with triage under arrival assumption')


if __name__ == '__main__':
    build()
