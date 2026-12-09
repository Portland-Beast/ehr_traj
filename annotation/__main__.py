"""CLI tools invoked by a real Codex agent; never a scripted model substitute.

The caller chooses queries and interprets actual returned evidence. Each call is
journaled. The retrospective anchor tool is explicitly barred from evaluation.
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from ehr_mcp.live_session import load_case, open_assignment, rel, seconds_at
from ehr_mcp.history_sources import Projection, stamp
from guidance.pe_wells import lookup
from screening import screen_candidates as source

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / 'local_work/checkpoint/annotation'
CASES = ('S09', 'S10', 'PE-R036')
PROMPT = ('Act as a retrospective annotation agent for suspected PE next-test decisions. '
          'For each assigned case inspect its boundary and retrospective screening anchor, '
          'search historical records, read supporting original passages and retrieve the '
          'fixed guideline. Propose clinically meaningful decisions potentially affected '
          'by history. Separate hindsight from decision-time evidence, retain unknown '
          'Wells items and eligibility, do not infer a correct test from observed action. '
          'Output 3 source-grounded nodes with gaps and provisional reference status. '
          'Use only actual tool results. Do not declare benchmark readiness.')

def now():
    return datetime.now(timezone.utc).isoformat()

def code_hashes():
    names=('annotation/__main__.py','ehr_mcp/live_session.py',
           'ehr_mcp/history_sources.py','screening/screen_candidates.py','guidance/pe_wells.py')
    return {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in names}

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')
    path.chmod(0o600)

def anchor(case):
    with open_assignment(case) as (archive, patient, visit, boundary, verified):
        projection = Projection(archive, patient, visit, boundary, 'full_history')
        events = source.events_for(archive, projection.visits, __import__('collections').Counter())[visit]
        _, _, event = source.group_events(events)
        table = 'hosp/labevents' if event['kind'] == 'dd' else 'note/radiology'
        key = 'labevent_id' if event['kind'] == 'dd' else 'note_id'
        row, = [r for r in source.rows(archive, table) if r[key] == event['id']]
        rownum = next(i for i,r in enumerate(source.rows(archive, table), 1) if r[key] == event['id'])
        text = row.get('text') or json.dumps({k:row.get(k) for k in ('value','valuenum','valueuom')})
        return dict(case_id=case, evidence_id='ANCHOR', source_table=table, source_row=rownum,
                    source_sha256=hashlib.sha256(json.dumps(row,sort_keys=True).encode()).hexdigest(),
                    event_at=rel(stamp(row['charttime']),projection.start),
                    available_at=rel(stamp(row['storetime']),projection.start) if row.get('storetime') else None,
                    text=projection.clean(text), retrospective_only=True,
                    warning='Screening test/report is for annotation only; excluded from decision-time input.',
                    boundary_basis='verified_target_order' if verified else 'screening_proxy')

def execute(case, tool, args):
    if tool == 'read_anchor':
        if args: raise ValueError('anchor takes no arguments')
        return anchor(case)
    if tool == 'lookup_guidance':
        return lookup(args['query'])
    if tool not in ('read_current','list_history','search_history','read_record'):
        raise ValueError('read-only tool required')
    session = load_case(case, 'full_history', 'strict')
    session.call('advance_time', {'to_boundary':True})
    result = session.call(tool,args)
    return dict(result, annotation_clock='observation_boundary', role='annotation', time_policy='strict')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    start=sub.add_parser('start'); start.add_argument('--run',required=True)
    call=sub.add_parser('call'); call.add_argument('--run',required=True);call.add_argument('--case',choices=CASES,required=True)
    call.add_argument('--tool',required=True);call.add_argument('--args',default='{}')
    finish=sub.add_parser('finish');finish.add_argument('--run',required=True);finish.add_argument('--output',required=True)
    args=parser.parse_args()
    if not args.run.replace('-','').replace('_','').isalnum(): raise ValueError('invalid run name')
    folder=RUNS/args.run
    if args.command=='start':
        if folder.exists(): raise ValueError('run already exists')
        folder.mkdir(parents=True,mode=0o700)
        manifest=dict(run_id=args.run, started_at=now(),purpose='checkpoint_annotation',role='annotation',
                      agent_runtime='Codex collaboration subagent',model='inherited host model; exact version not exposed',
                      model_version_verified=False,prompt=PROMPT,cases=list(CASES),time_policy='strict',
                      retrospective_anchor_is_evaluation_input=False,
                      guidance_sha256=hashlib.sha256((ROOT/'guidance/ng158.json').read_bytes()).hexdigest(),
                      code_sha256=code_hashes(),
                      tool_source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
        write(folder/'manifest.json',manifest)
        print(json.dumps(manifest,ensure_ascii=False)); return
    if not (folder/'manifest.json').is_file(): raise ValueError('unknown run')
    if (folder/'output.json').exists(): raise ValueError('run closed')
    manifest=json.loads((folder/'manifest.json').read_text())
    if manifest.get('code_sha256')!=code_hashes() or manifest['guidance_sha256']!=hashlib.sha256((ROOT/'guidance/ng158.json').read_bytes()).hexdigest():
        raise ValueError('implementation or guidance changed; start a new run')
    journal=folder/'calls.jsonl'
    if args.command=='call':
        request=dict(at=now(),case_id=args.case,tool=args.tool,args_raw=args.args)
        try:
            request['args']=json.loads(args.args)
            if not isinstance(request['args'],dict): raise ValueError('tool arguments must be an object')
            request.update(result=execute(args.case,args.tool,request['args']),is_error=False)
        except Exception as e:
            request.update(result={'error':str(e)},is_error=True)
        with journal.open('a') as f: f.write(json.dumps(request,ensure_ascii=False)+'\n')
        journal.chmod(0o600)
        print(json.dumps(request,ensure_ascii=False)); return
    output=json.loads(Path(args.output).read_text())
    calls=[json.loads(x) for x in journal.read_text().splitlines()]
    nodes=output['nodes']
    if not 3<=len(nodes)<=5 or len({n['case_id'] for n in nodes})!=len(nodes):
        raise ValueError('expected 3–5 different encounter nodes')
    for node in nodes:
        case=node['case_id']
        if case not in manifest['cases']: raise ValueError('case outside run assignment')
        required=('question','decision_time','history_influence','guideline_rationale','gaps')
        if any(not node.get(key) for key in required): raise ValueError('missing node question/time/influence/guideline rationale/gaps')
        successful=[c for c in calls if c['case_id']==case and not c['is_error']]
        reads={c['result']['record']['evidence_id'] for c in successful if c['tool']=='read_record'
               and c['result']['record'].get('visit_id') not in ('current',None)
               and seconds_at(c['result']['record']['event_at'])<0}
        passages={p['id'] for c in successful if c['tool']=='lookup_guidance' for p in c['result']['passages']}
        if not node['history_evidence_ids'] or not set(node['history_evidence_ids'])<=reads:
            raise ValueError('historical originals must be read')
        if not node['guideline_ids'] or not set(node['guideline_ids'])<=passages:
            raise ValueError('guidance must be retrieved')
        if not any(c['tool']=='read_anchor' for c in successful): raise ValueError('anchor not inspected')
        if node['status']!='proposed' or node['reference_choice'] is not None:
            raise ValueError('agent output remains provisional without independent review')
    write(folder/'output.json',output)
    write(folder/'receipt.json',dict(completed_at=now(),nodes=len(nodes),calls=len(calls),
          failed_calls=sum(c['is_error'] for c in calls),output_sha256=hashlib.sha256((folder/'output.json').read_bytes()).hexdigest(),
          semantic_review_required=True,model_version_verified=False))
    print('Saved actual agent output and receipt; independent semantic review required.')

if __name__=='__main__': main()
