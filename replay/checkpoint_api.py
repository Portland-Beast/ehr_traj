"""Read-only, sealed annotation demonstration for the local workbench.

One archive call becomes one observed result. There are no invented connection,
request/response timestamps, submission receipts, or live MCP sessions here.
"""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]/'local_work/checkpoint'
RUN_ID='checkpoint-real-01'
CASES=('S11','S09','S10','PE-R036')


def _read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sealed():
    """Validate the actual archive and its existing evidence review, not new UI."""
    folder=ROOT/'annotation'/RUN_ID
    manifest=_read(folder/'manifest.json')
    receipt=_read(folder/'receipt.json')
    delivery=_read(folder/'delivery-manifest.json')
    audit=_read(ROOT/'reviews/final-audit.json')
    for name in ('manifest.json','receipt.json','delivery-manifest.json','output.json','calls.jsonl'):
        relative=f'annotation/{RUN_ID}/{name}'
        if _digest(folder/name)!=audit['final_byte_checks'][relative]:
            raise ValueError('annotation archive seal mismatch')
    output=_read(folder/'output.json')
    calls=[json.loads(line) for line in (folder/'calls.jsonl').read_text(encoding='utf-8').splitlines()]
    decisions=_read(ROOT/'decisions.json')
    if (manifest['run_id']!=RUN_ID or delivery['run_id']!=RUN_ID or
        decisions['source_run']!=RUN_ID or output['run_id']!=RUN_ID or
        receipt['output_sha256']!=_digest(folder/'output.json') or
        delivery['actual_calls_sha256']!=_digest(folder/'calls.jsonl') or
        audit['final_byte_checks']['decisions.json']!=_digest(ROOT/'decisions.json') or
        len(calls)!=receipt['calls'] or
        sum(bool(c['is_error']) for c in calls)!=receipt['failed_calls'] or
        len(output['nodes'])!=receipt['nodes'] or len(decisions['nodes'])!=receipt['nodes'] or
        any(c['case_id'] not in CASES or not isinstance(c['args'],dict) for c in calls) or
        any(n['case_id'] not in CASES or n['status']!='supported_for_demo' for n in decisions['nodes'])):
        raise ValueError('annotation archive seal mismatch')
    return manifest,receipt,calls,decisions,audit,output


def _display_node(node):
    # These keys are raw-source audit material, never workbench payloads.
    omit={'source_note_id','package_sha256','raw_record_sha256','source_sha256',
          'source_text_offset','source_output_sha256','reviewed_at'}
    def clean(value):
        if isinstance(value,dict):return {k:clean(v) for k,v in value.items() if k not in omit}
        if isinstance(value,list):return [clean(v) for v in value]
        return value
    return clean(node)


def _trajectory(case,audit):
    if case not in CASES:raise FileNotFoundError('unknown demo case')
    name=f'trajectories/{case}/trajectory.json'
    path=ROOT/name
    if _digest(path)!=audit['final_byte_checks'][name]:
        raise ValueError('trajectory seal mismatch')
    raw=_read(path)
    fields=('schema_version','case','view','scope','time_unit','time_encoding','encounters','notes',
            'coverage','event_preview','event_preview_policy','event_count','source_row_count',
            'events_by_visit','unknown_event_time','unknown_release_time')
    return {key:raw[key] for key in fields}


def _run(manifest, receipt):
    return dict(id=RUN_ID, status='archived', started_at=manifest['started_at'],
                completed_at=receipt['completed_at'], agent_runtime=manifest['agent_runtime'],
                model=manifest['model'], model_version_verified=manifest['model_version_verified'],
                transport='cli', source_type='annotation_archive')


def summary():
    manifest,receipt,calls,decisions,audit,output=_sealed()
    counts=[]
    for case in CASES:
        tr=_trajectory(case,audit)
        counts.append(dict(case_id=case,encounters=len(tr['encounters']),clinical_events=tr['event_count'],
                           source_rows=tr['source_row_count'],notes=len(tr['notes'])))
    return dict(run=_run(manifest, receipt),
                receipt={key:receipt[key] for key in ('calls','failed_calls','nodes')},
                trajectories=counts,nodes=[_display_node(n) for n in decisions['nodes']],
                agent_output=_display_node(output),
                limits=['此为真实标注agent已完成运行的回看，不是正在直播的MCP接诊。',
                        '每条日志是一条已保存的工具调用；记录调用时刻，返回时刻未单独记录。',
                        '回顾性锚点只用于标注，不得进入决策时评测输入。',
                        '参考检查、真实首单与临床双人签署仍待核；模型精确版本未知。'],
                archive_review_status='independently_reviewed_for_expected_progress',
                formal_benchmark_ready=False)


def _events(calls, case=None):
    result=[]
    for i,call in enumerate(calls,1):
        if case is not None and call['case_id'] != case:
            continue
        result.append(dict(seq=len(result)+1,source_seq=i,call_id=f'annotation-{i}',type='call_failed' if call['is_error'] else 'call_returned',
                           tool=call['tool'],arguments=call['args'],case_id=call['case_id'],at=call['at'],
                           result=call['result'],source_type='annotation_archive',return_time_recorded=False,
                           timestamp_basis='recorded_call_time'))
    return result


def events():
    _,_,calls,_,_,_=_sealed()
    return dict(run_id=RUN_ID,events=_events(calls))


def case_replay(case):
    manifest,receipt,calls,decisions,audit,_=_sealed()
    return dict(run=_run(manifest, receipt), case_id=case, trajectory=_trajectory(case, audit),
                events=_events(calls, case),
                nodes=[_display_node(n) for n in decisions['nodes'] if n['case_id'] == case])


def trajectory(case):
    _,_,_,_,audit,_=_sealed()
    return dict(trajectory=_trajectory(case,audit))


def record(case,source_ref):
    if case not in CASES or not isinstance(source_ref,str):raise FileNotFoundError('unknown demo record')
    tr=trajectory(case)['trajectory']
    matches=[n for n in tr['notes'] if n['source_ref']==source_ref]
    if len(matches)!=1:raise FileNotFoundError('unknown demo record')
    return dict(record=matches[0],case_id=case,view='retrospective_research_only')
