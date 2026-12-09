"""Trace the 32 single-order leads against other results and order transactions."""
import csv
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from zipfile import ZipFile

from . import screen_candidates as source
from .reassess_pe import OUT


def minutes(a, b):
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 60


def examine(archive, candidate, lead):
    visits = source.visits_for(archive)
    visit = candidate['visit']
    lab = lead['pathway'] == source.STRATA[0]
    orders = [r for r in source.rows(archive, 'hosp/poe')
              if source.link_visit(r, visits, 'ordertime')[0] == visit and
              (r['order_type'] == 'Lab' if lab else
               r['order_type'] == 'Radiology' and r['order_subtype'] in ('CT Scan','Angio'))]
    order, = [r for r in orders if r['poe_id'] == lead['poe_id']]
    start = order['ordertime']
    anchor = candidate['boundary'].replace('T',' ')
    assert start == lead['ordertime'] and start <= anchor
    labels = defaultdict(list)
    if lab:
        labels.update({r['itemid']:[r['label']] for r in source.rows(archive,'hosp/d_labitems')})
        table, id_col, label_col = 'hosp/labevents','labevent_id','itemid'
    else:
        for r in source.rows(archive,'note/radiology_detail'):
            if r['field_name']=='exam_name':
                labels[r['note_id']].append(r['field_value'])
        table, id_col, label_col = 'note/radiology','note_id','note_id'
    timeline = []
    for r in source.rows(archive,table):
        if source.link_visit(r,visits)[0]!=visit or (not lab and r['note_type']!='RR'):
            continue
        names = labels[r[label_col]]
        is_target = r[id_col]==lead['target_id']
        is_comparable = lab or is_target or any(re.search(r'\b(?:CT|CTA|CTPA)\b|ANGIOGRA', n,re.I) for n in names)
        timeline.append(dict(id=r[id_col], at=r['charttime'], names=names, comparable=is_comparable,
                             target=is_target, specimen=r.get('specimen_id')))
    target, = [r for r in timeline if r['target']]
    assert target['at']==anchor
    competing = [r for r in timeline if start<=r['at']<=anchor and r['comparable'] and not r['target']]
    changes = [r for r in orders if start<=r['ordertime']<=anchor and r['transaction_type']!='New']
    previous = [r for r in orders if r['transaction_type']=='New' and r['ordertime']<source.visit_start(visits[visit])]
    return dict(candidate_id=lead['candidate_id'],pathway=lead['pathway'],poe_id=lead['poe_id'],
                target_id=target['id'],order_at=start,target_at=anchor,
                minutes_to_target=round(minutes(start,anchor),2),other_results=len(competing),
                other_specimens=len({r['specimen'] for r in competing if r['specimen'] and r['specimen']!=target['specimen']}),
                prestart_new_orders=len(previous),intervening_transactions=len(changes),
                other_result_ids=[r['id'] for r in competing],
                orders=[{k:r[k] for k in ('poe_id','ordertime','order_subtype','transaction_type','discontinue_of_poe_id','discontinued_by_poe_id')} for r in orders],
                results=sorted(timeline,key=lambda r:r['at']),verified_cutoff=None)


def main():
    candidates={r['candidate_id']:r for r in json.loads((OUT/'candidates.json').read_text())}
    with (OUT/'single-order-leads.csv').open() as f:
        leads=list(csv.DictReader(f))
    results=[]
    for lead in leads:
        c=candidates[lead['candidate_id']]
        with ZipFile(source.PACKS/('patient-'+c['patient']+'.zip')) as z:
            results.append(examine(z,c,lead))
    assert len(results)==len({r['candidate_id'] for r in results})==len(leads)
    for ext in ('json','csv'):
        path=OUT/('single-order-timelines.'+ext)
        tmp=path.with_suffix('.tmp')
        with tmp.open('w',newline='') as f:
            if ext=='json':
                json.dump(results,f,ensure_ascii=False)
            else:
                keys=['candidate_id','pathway','minutes_to_target','other_results','other_specimens','prestart_new_orders','intervening_transactions','verified_cutoff']
                writer=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore')
                writer.writeheader();writer.writerows(results)
        tmp.chmod(0o600);tmp.replace(path)
    print(Counter((r['pathway'],bool(r['other_results'])) for r in results))
    for r in results:
        if r['candidate_id']=='PE-R133':
            print({k:r[k] for k in ('minutes_to_target','other_results','prestart_new_orders','intervening_transactions')})
    print('CT missing exam metadata',sum(not t['names'] for r in results if r['pathway']!=source.STRATA[0] for t in r['results']))


if __name__=='__main__':
    main()
