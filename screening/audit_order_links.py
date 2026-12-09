"""Audit potential order identifiers and provider matches without assigning a clinical cutoff."""
import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from zipfile import ZipFile

from . import screen_candidates as source
from .reassess_pe import OUT


def audit():
    candidates = json.loads((OUT / 'candidates.json').read_text())
    by_patient = defaultdict(list)
    for candidate in candidates:
        by_patient[candidate['patient']].append(candidate)
    columns = defaultdict(set)
    details = defaultdict(set)
    result = []
    for path in sorted(source.PACKS.glob('patient-*.zip')):
        patient = path.stem.removeprefix('patient-')
        with ZipFile(path) as archive:
            for name in archive.namelist():
                if name.endswith('.csv.gz'):
                    with archive.open(name) as member, gzip.open(member, 'rt', newline='') as stream:
                        columns[name.removesuffix('.csv.gz')].update(next(csv.reader(stream)))
            poe_details = defaultdict(list)
            for row in source.rows(archive, 'hosp/poe_detail'):
                poe_details[row['poe_id']].append(row)
            visits = source.visits_for(archive)
            orders = list(source.rows(archive, 'hosp/poe'))
            order_ids = {r['poe_id'] for r in orders}
            for order in orders:
                for field in poe_details[order['poe_id']]:
                    details['POE/' + order['order_type']].add(field['field_name'])
            events = source.events_for(archive, visits, Counter())
            labs = {r['labevent_id']:r for r in source.rows(archive,'hosp/labevents')}
            notes = {r['note_id']:r for r in source.rows(archive,'note/radiology')}
            rad_details = defaultdict(list)
            for r in source.rows(archive,'note/radiology_detail'):
                rad_details[r['note_id']].append(r)
            for c in by_patient[patient]:
                _, _, first = source.group_events(events[c['visit']])
                assert first['time'] == c['boundary'].replace('T',' ')
                lab = first['kind'] == 'dd'
                target = (labs if lab else notes)[first['id']]
                linked = rad_details[first['id']] if not lab else []
                details['target_radiology'].update(r['field_name'] for r in linked)
                # Match complete tokens. A POE-shaped substring inside a different
                # identifier (e.g. a note ID) is not a cross-reference.
                contents = '\n'.join([target.get('comments',''),target.get('text',''),
                                       *(f['field_value'] for f in linked)])
                ids = sorted(set(re.findall(r'(?<![\w-])\d+-\d+(?![\w-])', contents)) & order_ids)
                start = source.visit_start(visits[c['visit']])
                nearby = [r for r in orders if r['transaction_type']=='New' and
                          start <= r['ordertime'] <= first['time'] and
                          source.link_visit(r,visits,'ordertime')[0] == c['visit'] and
                          (r['order_type']=='Lab' if lab else
                           r['order_type']=='Radiology' and r['order_subtype'] in ('CT Scan','Angio'))]
                provider = target.get('order_provider_id')
                result.append(dict(candidate_id=c['candidate_id'],pathway=c['pathway'],kind=first['kind'],
                                   target_id=first['id'],order_tokens_in_target=ids,
                                   generic_count=len(nearby),
                                   unique_order_lead={k:nearby[0][k] for k in ('poe_id','ordertime','order_subtype')} if len(nearby)==1 else None,
                                   target_provider_present=bool(provider),
                                   same_provider_orders=[r['poe_id'] for r in nearby if provider and provider==r['order_provider_id']],
                                   verified_cutoff=None))
    assert len(result) == len(candidates) == len({r['candidate_id'] for r in result})
    report = dict(columns={k:sorted(v) for k,v in columns.items()},
                  detail_fields={k:sorted(v) for k,v in details.items()},records=result)
    dest=OUT/'order-link-audit.json'
    temp=dest.with_suffix('.tmp')
    temp.write_text(json.dumps(report,ensure_ascii=False,indent=2)); temp.chmod(0o600); temp.replace(dest)
    leads = [r for r in result if r['pathway'] in source.STRATA[:2] and r['unique_order_lead']]
    queue = OUT/'single-order-leads.csv'
    temp = queue.with_suffix('.tmp')
    with temp.open('w',newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['candidate_id','pathway','target_id','poe_id','ordertime','order_subtype','review_status'])
        for r in sorted(leads,key=lambda r:r['candidate_id']):
            order = r['unique_order_lead']
            writer.writerow([r['candidate_id'],r['pathway'],r['target_id'],order['poe_id'],
                             order['ordertime'],order['order_subtype'],'unverified_generic_order'])
    temp.chmod(0o600); temp.replace(queue)
    print('Candidate anchors',len(result),'POE text matches',sum(bool(r['order_tokens_in_target']) for r in result))
    dd=[r for r in result if r['kind']=='dd']
    print('D-dimer',len(dd),'with provider',sum(r['target_provider_present'] for r in dd),
          'provider match counts',dict(Counter(len(r['same_provider_orders']) for r in dd)))
    print('Lab-detail fields',report['detail_fields'].get('POE/Lab',[]),
          'radiology-detail fields',report['detail_fields'].get('POE/Radiology',[]),
          'target report metadata',report['detail_fields'].get('target_radiology'))
    print('Tables with POE ID',sorted(k for k,v in columns.items() if 'poe_id' in v))


if __name__=='__main__':
    audit()
