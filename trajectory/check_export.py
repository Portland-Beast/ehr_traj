"""Independent source-row and event coverage audit of a trajectory export."""
import csv
import gzip
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

from screening.screen_candidates import ROOT


def check(folder, root=ROOT):
    folder=Path(folder)
    data=json.loads((folder/'trajectory.json').read_text())
    case=data['case']
    if case.startswith('PE-R'):
        roster=json.loads((root/'local_work/exploration/cases.json').read_text())
        entry,=[r for r in roster['records'] if r['candidate_id']==case]
        slot=dict(subject_id=entry['patient_key'],visit_key=entry['visit_key'])
    else:
        with (root/'local_work/screening/sample.csv').open(encoding='utf-8-sig') as f:
            slot,=[r for r in csv.DictReader(f) if r['candidate_id']==case]
    package=root/'reviewer_03/patient_packages'/('patient-'+slot['subject_id']+'.zip')
    assert hashlib.sha256(package.read_bytes()).hexdigest()==data['manifest']['package_sha256']
    with ZipFile(package) as archive:
        tables={}
        for member in archive.namelist():
            if member.endswith('.csv.gz'):
                with gzip.open(archive.open(member),'rt',encoding='utf-8',newline='') as stream:
                    tables[member.removesuffix('.csv.gz')]=list(csv.DictReader(stream))
    assert data['coverage']=={t:len(r) for t,r in tables.items()}
    admissions=tables['hosp/admissions']; ed=tables['ed/edstays']; icu=tables['icu/icustays']
    keys={r['hadm_id'] for r in admissions}|{r['hadm_id'] or 'ED-'+r['stay_id'] for r in ed}
    start={r['hadm_id']:min(x for x in [r['admittime'],r['edregtime']] if x) for r in admissions}
    for e in ed:
        k=e['hadm_id'] or 'ED-'+e['stay_id']
        start[k]=min(start.get(k,e['intime']),e['intime'])
    ordered=sorted(keys,key=lambda k:(start[k],k))
    alias={k:f'V{i:02}' for i,k in enumerate(ordered,1)}
    base=datetime.fromisoformat(start[ordered[0]]).replace(hour=0,minute=0,second=0,microsecond=0)
    def offset(s):
        if not s:return None
        seconds=(datetime.fromisoformat(s)-base).total_seconds()
        return int(seconds) if seconds.is_integer() else seconds
    assert len(data['encounters'])==len(keys)
    for k,v in zip(ordered,data['encounters']):
        assert v['id']==alias[k] and v['start']==offset(start[k])
        a=[r for r in admissions if r['hadm_id']==k]
        ends=[r['dischtime'] for r in a] or [r['outtime'] for r in ed if 'ED-'+r['stay_id']==k]
        assert v['end']==offset(max(ends))
        assert v['ed_intervals']==[[offset(r['intime']),offset(r['outtime'])] for r in ed if (r['hadm_id'] or 'ED-'+r['stay_id'])==k]
        assert v['icu_intervals']==[[offset(r['intime']),offset(r['outtime'])] for r in icu if r['hadm_id']==k]
    source_ids=set()
    with gzip.open(folder/data['source_file'],'rt',encoding='utf-8') as stream:
        for line in stream:
            s=json.loads(line)
            assert s['id'] not in source_ids
            source_ids.add(s['id'])
            original=tables[s['table']][s['row_number']-1]
            assert original==s['payload']
            expected=json.dumps(original,ensure_ascii=False,sort_keys=True,separators=(',',':'))
            assert hashlib.sha256(expected.encode()).hexdigest()==s['row_sha256']
    assert len(source_ids)==sum(len(t) for t in tables.values())
    # Keep the exclusion policy explicit here instead of importing the builder's list.
    not_events={'hosp/admissions','ed/edstays','icu/icustays','hosp/patients','hosp/d_labitems',
                'hosp/d_icd_diagnoses','hosp/d_icd_procedures','hosp/d_hcpcs','icu/d_items','icu/caregiver',
                'note/radiology_detail','hosp/emar_detail'}
    expected_ids={f'{t}:{i}' for t,rr in tables.items() if t not in not_events for i in range(1,len(rr)+1)}
    events=[]; ids=set(); counts=Counter()
    with gzip.open(folder/data['events_file'],'rt',encoding='utf-8') as stream:
        for line in stream:
            e=json.loads(line); original=tables[e['source_table']][e['row_number']-1]
            assert e['id']==e['source_ref']==f"{e['source_table']}:{e['row_number']}" and e['id'] not in ids
            ids.add(e['id']); events.append(e); counts[e['visit_id'] or 'patient_level']+=1
            event=original.get('charttime') or original.get('starttime') or original.get('ordertime') or original.get('transfertime')
            if e['precision'] in ('second','subsecond'):
                assert e['event_at']==offset(event)
                release=original.get('storetime')
                expected_available=max(offset(event),offset(release)) if event and release else None
                assert e['available_at']==expected_available
            elif e['precision']=='day':
                day=original.get('chartdate') or original.get('startdate')
                assert e['event_at']==offset(day) and e['event_end']==offset(day)+86400
                assert e['available_at'] is None
            elif e['precision']=='encounter_interval':
                stay=next(r for r in ed if r['stay_id']==original['stay_id'])
                assert e['event_at']==offset(stay['intime']) and e['event_end']==offset(stay['outtime'])
                assert e['available_at'] is None
            else:
                assert e['event_at'] is None and e['available_at'] is None
            assert e['availability_verified']==(e['available_at'] is not None)
            if e['available_at'] is not None:
                assert e['availability_precision']==('subsecond' if datetime.fromisoformat(original['storetime']).microsecond else 'second') or e['available_at']==e['event_at']
            if original.get('hadm_id'):
                assert e['visit_id']==alias.get(original['hadm_id'])
    assert ids==expected_ids
    assert events==sorted(events,key=lambda e:(e['event_at'] is None,e['event_at'] or 0,e['id']))
    assert dict(counts)==data['events_by_visit'] and len(events)==data['event_count']
    assert data['source_row_count']==len(source_ids)
    for name,sha in data['files'].items():
        assert hashlib.sha256((folder/name).read_bytes()).hexdigest()==sha
    notes=data['notes']
    expected_notes={f'{t}:{i}' for t in ('note/radiology','note/discharge') for i in range(1,len(tables[t])+1)}
    assert {n['id'] for n in notes}==expected_notes
    html=(folder/'index.html').read_text()
    assert all('id="'+v['id']+'"' in html for v in data['encounters'])
    assert slot['subject_id'] not in html
    assert all(r['hadm_id'] not in html for r in admissions)
    assert '<script' not in html
    from .builder import decision_events
    known=[e for e in events if e['available_at'] is not None]
    if known:
        cutoff=known[len(known)//2]['available_at']
        expected={e['id'] for e in events if e['available_at'] is not None and
                  e['event_at'] is not None and e['event_at']<=e['available_at']<=cutoff and e['available_at']<cutoff}
        assert {e['id'] for e in decision_events(folder,cutoff,cutoff)}==expected
        assert any(e['available_at']==cutoff for e in known)
        assert all(e['visit_id']=='V01' for e in decision_events(folder,cutoff,cutoff,visit_id='V01',current_only=True))
    try:
        list(decision_events(folder,0,1,current_only=True))
    except ValueError:
        pass
    else:
        raise AssertionError('current-only view allowed an unassigned encounter')
    fractional=[e for e in known if e['available_at']!=int(e['available_at'])]
    if fractional:
        sample=fractional[0];release=sample['available_at'];before=release//1
        assert sample['id'] not in {e['id'] for e in decision_events(folder,before,release+1)}
        assert sample['id'] in {e['id'] for e in decision_events(folder,release,release+1)}
        assert sample['id'] not in {e['id'] for e in decision_events(folder,release+1,release)}
    result=dict(status='passed',case=case,encounters=len(keys),source_tables=len(tables),source_rows=len(source_ids),
                clinical_events=len(events),notes=len(notes),checks=['all_source_rows_exactly_equal_original_csv',
                'source_hashes','all_non_dictionary_events_once','encounter_interval_and_ED_ICU_coverage',
                'event_and_release_time','chronological_order_unknown_last','note_coverage','html_aliases_and_no_script',
                'strict_cutoff_equal_and_late_rows_excluded','current_only_requires_visit_and_filters_it',
                'fractional_release_not_truncated_or_opened_early'],fractional_release_rows=len(fractional),
                limitations=['technical source verification is not clinical semantic review',
                            'source files are restricted local originals and contain source identifiers',
                            'unknown release rows remain unavailable to strict decision view'])
    (folder/'check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    (folder/'check.json').chmod(0o600)
    return result
