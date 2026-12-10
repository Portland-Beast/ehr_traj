"""Reassess every PE-screening candidate without replacing reviewed S01–S18.

Private evidence goes to local_work/pe-reassessment; stdout contains aggregates.
No automated eligibility or reference answer is asserted.
"""
import csv
import json
from collections import Counter
from datetime import datetime
from zipfile import ZipFile
from . import screen_candidates as screen
from ehr_mcp.history_sources import project_rows

OUT = screen.ROOT / 'local_work/pe-reassessment'


def main():
    pool, discovery = screen.discover()
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    for index, candidate in enumerate(pool, 1):
        with ZipFile(screen.PACKS / ('patient-' + candidate['sid'] + '.zip')) as archive:
            item = dict(candidate, candidate_id=f'PE-R{index:03d}')
            review = screen.local_evidence(item, archive)
            visit = screen.visits_for(archive)[candidate['visit']]
            start = datetime.fromisoformat(screen.visit_start(visit))
            boundary = datetime.fromisoformat(candidate['first']['time'])
            invalid_window = boundary < start
            if invalid_window:
                projected = []
            else:
                start, boundary, projected = project_rows(archive, candidate['sid'], candidate['visit'],
                                                           candidate['first']['time'], 'full_history')
            current = [r for r in projected if r.visit == candidate['visit']]
            history = [r for r in projected if r.visit != candidate['visit']]
            arrivals = {e['stay_id']: e['intime'] for e in visit.ed}
            triage = [r for r in screen.rows(archive, 'ed/triage') if r['stay_id'] in arrivals]
            arrival_assumption_visible = not invalid_window and any(
                arrivals[row['stay_id']] and datetime.fromisoformat(arrivals[row['stay_id']]) < boundary
                for row in triage
            )
            notes = [r for r in current if r.source.startswith(('note/discharge ', 'note/radiology '))]
            codes = [r for r in history if '编码发布时间未知' in r.source]
            gaps = ['首次 PE 目标医嘱及真实截止时间待核', '七项 Wells、适用性及历史影响需逐条核验']
            if invalid_window: gaps.append('筛查锚点早于关联就诊起点；需复核归属或时间，未建立 MCP 投影')
            if not notes: gaps.append('代理截止前无当前原始文书')
            if not triage: gaps.append('无对应急诊分诊记录')
            elif not any(r.source.startswith('ed/triage ') for r in current):
                gaps.append('有分诊记录但保守代理时间不早于截止，未开放给 agent')
            if candidate['group'] == screen.STRATA[2]:
                status = 'aortic_exclusion_lead'
            elif candidate['group'] == '其他候选':
                status = 'intent_review_required'
            else:
                status = 'decision_review_required'
            results.append(dict(candidate_id=review['candidate_id'], patient=candidate['sid'],
                visit=candidate['visit'], pathway=candidate['group'], status=status,
                projection_valid=not invalid_window, boundary=boundary.isoformat(), boundary_basis='screening_proxy',
                exact_order_candidates=review['exact_count'], current_records=len(current),
                current_original_notes=len(notes), current_note_sources=dict(Counter(r.source.split(' ·')[0] for r in notes)),
                triage_rows=len(triage), triage_chiefcomplaints=sum(bool(r['chiefcomplaint']) for r in triage),
                visible_triage_rows=sum(r.source.startswith('ed/triage ') for r in current),
                arrival_assumption_visible=arrival_assumption_visible,
                historical_code_leads=len(codes), history_records=len(history),
                prior_vte_screen=review['history'], evidence=review['evidence'], gaps=gaps,
                reference_decision=None, qualified=None))
    summary = dict(discovery=discovery, total_candidates=len(results),
        status_counts=dict(Counter(r['status'] for r in results)),
        invalid_time_windows=sum(not r['projection_valid'] for r in results),
        with_triage=sum(r['triage_rows'] > 0 for r in results),
        with_visible_triage=sum(r['visible_triage_rows'] > 0 for r in results),
        with_current_original_notes=sum(r['current_original_notes'] > 0 for r in results),
        with_historical_codes=sum(r['historical_code_leads'] > 0 for r in results),
        with_named_order_candidates=sum(r['exact_order_candidates'] > 0 for r in results),
        automatically_qualified=0,
        qualification_note='这是全候选证据覆盖审计，不是双人临床核验；0 不表示没有可出题病例。')
    (OUT / 'candidates.json').write_text(json.dumps(results, ensure_ascii=False, indent=2)+'\n')
    (OUT / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2)+'\n')
    # Prioritize evidence-rich leads, without asserting that more records imply eligibility.
    results.sort(key=lambda r: (r['projection_valid'], r['status'] == 'decision_review_required',
        bool(r['current_original_notes']), bool(r['visible_triage_rows']),
        '未知' not in r['prior_vte_screen'], r['current_original_notes']), reverse=True)
    columns = ['candidate_id','pathway','status','current_original_notes','triage_rows',
               'visible_triage_rows','historical_code_leads','exact_order_candidates']
    review_path = OUT / 'review.csv'
    review_fields = ['reviewer','verified_cutoff','reference_decision','decision','source_refs']
    if review_path.exists():
        with review_path.open(newline='') as previous:
            rows = list(csv.DictReader(previous))
        if any(any(r.get(k) for k in review_fields) for r in rows):
            # Preserve
            # the human sheet separately from regenerated machine coverage.
            review_path = OUT / 'review-coverage.csv'
    temp = review_path.with_suffix('.tmp')
    with temp.open('w', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=columns+review_fields, extrasaction='ignore')
        writer.writeheader(); writer.writerows(results)
    temp.replace(review_path)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
