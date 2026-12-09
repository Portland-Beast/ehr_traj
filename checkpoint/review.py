"""Prepare provenance for independent review, or verify it; never approve nodes.

An independent reviewer must assess clinical meaning and explicitly record their
decision. This command cannot turn a model proposal into supported_for_demo.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path

from annotation.__main__ import execute, code_hashes
from ehr_mcp.live_session import open_assignment, rel
from ehr_mcp.history_sources import stamp
from screening import screen_candidates as source

ROOT=source.ROOT
OUT=ROOT/'local_work/checkpoint'

def load(path): return json.loads(path.read_text())
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def prepare(run, replay=False):
    if not run.replace('-','').replace('_','').isalnum(): raise ValueError('invalid run')
    folder=OUT/'annotation'/run
    output=load(folder/'output.json');manifest=load(folder/'manifest.json');receipt=load(folder/'receipt.json')
    calls=[json.loads(x) for x in (folder/'calls.jsonl').read_text().splitlines()]
    assert sha(folder/'output.json')==receipt['output_sha256']
    assert manifest['code_sha256']==code_hashes()
    assert sha(ROOT/'guidance/ng158.json')==manifest['guidance_sha256']
    assert len(calls)==receipt['calls'] and sum(c['is_error'] for c in calls)==receipt['failed_calls']
    if replay:
        for call in calls:
            if not call['is_error']:
                assert execute(call['case_id'],call['tool'],call['args'])==call['result']
    nodes=[]
    for original in output['nodes']:
        node=copy.deepcopy(original);case=node['case_id']
        successful=[c for c in calls if c['case_id']==case and not c['is_error']]
        fetched={p['id'] for c in successful if c['tool']=='lookup_guidance' for p in c['result']['passages']}
        assert set(node['guideline_ids'])<=fetched
        with open_assignment(case) as (archive,patient,visit,boundary,verified):
            visits=source.visits_for(archive);start=stamp(source.visit_start(visits[visit]))
            aliases={k:f'V{i:02}' for i,k in enumerate(sorted(visits,key=lambda k:(source.visit_start(visits[k]),k)),1)}
            node.update(trajectory_path=f'trajectories/{case}/index.html',target_trajectory_visit=aliases[visit])
            evidence=node['history_evidence']+node.get('current_context',{}).get('current_evidence',[])
            for e in evidence:
                chunks=[c['result'] for c in successful if c['tool']=='read_record' and c['result']['record']['evidence_id']==e['evidence_id']]
                assert any(r['offset']<=e['start']<e['end']<=r['offset']+len(r['record']['text']) and r['record']['text'][e['start']-r['offset']:e['end']-r['offset']]==e['excerpt'] for r in chunks)
                table=e['source_locator'].split(' · ')[0]
                matches=[(i,r) for i,r in enumerate(source.rows(archive,table),1)
                         if e['excerpt'].strip() in r.get('text','') and
                         rel(stamp(r['charttime']),start)==e['event_at'] and
                         rel(max(stamp(r['charttime']),stamp(r['storetime'])),start)==e['available_at']]
                # If a transformed excerpt cannot uniquely resolve, require manual
                # review of the original. Never guess a row or waive the check.
                assert len(matches)==1, 'excerpt requires manual source resolution'
                rownum,row=matches[0]
                linked,method=source.link_visit(row,visits)
                assert row['subject_id']==patient
                if e in node['history_evidence']:
                    assert stamp(row['storetime'])<start and linked!=visit
                else:
                    assert max(stamp(row['charttime']),stamp(row['storetime']))<stamp(boundary)
                e.update(source_ref=f'{table}:{rownum}',source_table=table,source_row=rownum,
                         package_sha256=sha(archive.filename),trajectory_visit=aliases.get(linked),link_method=method)
            anchor=node['retrospective_anchor']
            raw=list(source.rows(archive,anchor['source_table']))[anchor['source_row']-1]
            assert raw['subject_id']==patient and anchor['retrospective_only']
            assert hashlib.sha256(json.dumps(raw,sort_keys=True).encode()).hexdigest()==anchor['source_sha256']
            assert rel(stamp(raw['charttime']),start)==node['decision_time']['value']
            anchor.update(source_ref=f"{anchor['source_table']}:{anchor['source_row']}",package_sha256=sha(archive.filename))
        node['history_evidence_ids']=list(dict.fromkeys(node['history_evidence_ids']))
        node['status']='proposed'
        nodes.append(node)
    return dict(version=1,source_run=run,nodes=nodes,source_output_sha256=receipt['output_sha256'],
                review_required=True,clinical_dual_human_signoff=False,formal_benchmark_ready=False)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',required=True)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prepare',type=Path);mode.add_argument('--verify',type=Path)
    p.add_argument('--replay',action='store_true');args=p.parse_args()
    expected=prepare(args.run,args.replay)
    if args.prepare:
        # x-mode never replaces a model output or prior review.
        with args.prepare.open('x') as f:f.write(json.dumps(expected,ensure_ascii=False,indent=2)+'\n')
        args.prepare.chmod(0o600)
        print('Prepared source-grounded draft; all nodes remain proposed. Independent semantic review required.')
        return
    reviewed=load(args.verify)
    assert reviewed['source_run']==args.run
    assert len(reviewed['nodes'])==len(expected['nodes'])
    for node,want in zip(reviewed['nodes'],expected['nodes']):
        for key in ('case_id','question','decision_time','history_evidence_ids','history_influence','guideline_ids',
                    'guideline_rationale','reference_choice','trajectory_path','target_trajectory_visit'):
            assert node[key]==want[key],key
        groups=[(node['history_evidence'],want['history_evidence']),
                (node.get('current_context',{}).get('current_evidence',[]),want.get('current_context',{}).get('current_evidence',[]))]
        for actual_group,want_group in groups:
            assert len(actual_group)==len(want_group)
            for actual_e,want_e in zip(actual_group,want_group):
                for key,value in want_e.items():assert actual_e[key]==value,key
        if node['status']=='supported_for_demo':
            assert node.get('review') and node['reference_choice'] is None
    print('PASS technical provenance, frozen output and source references; semantic approval remains the reviewer responsibility.')

if __name__=='__main__':main()
