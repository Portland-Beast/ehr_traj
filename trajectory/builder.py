"""Source-complete local trajectory export. Retrospective output is never an agent view."""
import csv
import gzip
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

from screening.screen_candidates import ROOT, rows, visits_for, visit_start, link_visit

DEFAULT_OUTPUT = ROOT / 'local_work/checkpoint/trajectories'
CONTEXT = {'hosp/admissions', 'ed/edstays', 'icu/icustays', 'hosp/patients'}
NON_EVENTS = CONTEXT | {'hosp/d_labitems', 'hosp/d_icd_diagnoses', 'hosp/d_icd_procedures',
    'hosp/d_hcpcs', 'icu/d_items', 'icu/caregiver', 'note/radiology_detail', 'hosp/emar_detail'}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(row):
    return json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def assignment(case, root=ROOT):
    if re.fullmatch(r'S(?:0[1-9]|1[0-8])', case):
        with (root/'local_work/screening/sample.csv').open(encoding='utf-8-sig', newline='') as f:
            item, = [r for r in csv.DictReader(f) if r['candidate_id'] == case]
    elif re.fullmatch(r'PE-R\d{3}', case):
        roster=json.loads((root/'local_work/exploration/cases.json').read_text())
        entry, = [r for r in roster['records'] if r['candidate_id']==case]
        item=dict(subject_id=entry['patient_key'],visit_key=entry['visit_key'],candidate_id=case)
    else:
        raise ValueError('case must be a locally assigned screened or exploration alias')
    package = root/'reviewer_03/patient_packages'/('patient-'+item['subject_id']+'.zip')
    with (root/'reviewer_03/assigned_patients.csv').open(encoding='utf-8-sig', newline='') as f:
        assigned, = [r for r in csv.DictReader(f) if r['bundle_filename'] == package.name]
    if digest(package) != assigned['sha256']:
        raise ValueError('package checksum mismatch')
    return item, package


def temporal(table, row, ed):
    """Do not invent publication times; date-only and triage stay imprecise."""
    at = row.get('charttime') or row.get('starttime') or row.get('ordertime') or row.get('transfertime')
    end = row.get('endtime') or row.get('stoptime')
    available = None
    precision = ('subsecond' if datetime.fromisoformat(at).microsecond else 'second') if at else 'unknown'
    basis = 'documented_event_time' if at else 'missing_event_time'
    if not at and (row.get('chartdate') or row.get('startdate')):
        at = row.get('chartdate') or row['startdate']
        end = (datetime.fromisoformat(at) + timedelta(days=1)).isoformat(sep=' ')
        precision, basis = 'day', 'documented_date_interval'
    if table == 'ed/triage':
        stay = ed.get(row.get('stay_id'), {})
        at, end = stay.get('intime'), stay.get('outtime')
        precision, basis = 'encounter_interval', 'triage_row_has_no_independent_timestamp'
    # A coding row's publication is unknown, even if a procedure date exists.
    release = row.get('storetime')
    if at and release and precision in ('second','subsecond'):
        available = max(datetime.fromisoformat(at), datetime.fromisoformat(release)).isoformat(sep=' ')
        basis = 'event_and_storetime'
    return dict(event_at=at or None, event_end=end or None, available_at=available,
                precision=precision, time_basis=basis, availability_verified=available is not None,
                availability_precision=('subsecond' if datetime.fromisoformat(available).microsecond else 'second') if available else 'unknown',
                availability_missing_reason=None if available else 'no_verified_release_timestamp')


def attach(row, table, visits, ed, icu):
    if row.get('hadm_id'):
        key = row['hadm_id']
        return (key, 'original_hadm_id') if key in visits else (None, 'unknown_hadm_id')
    if row.get('stay_id'):
        stay = row['stay_id']
        if stay in ed:
            key = ed[stay]['hadm_id'] or 'ED-'+stay
            return key, 'original_ed_stay_id'
        if stay in icu:
            return icu[stay]['hadm_id'], 'original_icu_stay_id'
    at = row.get('charttime') or row.get('starttime') or row.get('ordertime')
    if at:
        key, why = link_visit(dict(row, hadm_id='', charttime=at), visits)
        return key or None, 'unique_time_window' if key else why
    return None, 'no_unique_encounter_key_or_precise_time'


def build(case='S11', output=DEFAULT_OUTPUT, root=ROOT):
    item, package = assignment(case, root)
    folder = Path(output)/case
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Replace only this command's generated files; source packages and annotations are untouched.
    with ZipFile(package) as archive:
        visits = visits_for(archive)
        keys = sorted(visits, key=lambda k: (visit_start(visits[k]), k))
        aliases = {key: f'V{i:02}' for i, key in enumerate(keys, 1)}
        base = datetime.fromisoformat(visit_start(visits[keys[0]])).replace(hour=0, minute=0, second=0, microsecond=0)
        ed = {r['stay_id']: r for r in rows(archive, 'ed/edstays')}
        icu = {r['stay_id']: r for r in rows(archive, 'icu/icustays')}
        lab_labels = {r['itemid']:r['label'] for r in rows(archive,'hosp/d_labitems')}
        icu_labels = {r['itemid']:r['label'] for r in rows(archive,'icu/d_items')}
        diagnoses = {(r['icd_code'],r['icd_version']):r['long_title'] for r in rows(archive,'hosp/d_icd_diagnoses')}
        procedures = {(r['icd_code'],r['icd_version']):r['long_title'] for r in rows(archive,'hosp/d_icd_procedures')}
        def relative(at):
            if not at:
                return None
            seconds=(datetime.fromisoformat(at)-base).total_seconds()
            return int(seconds) if seconds.is_integer() else seconds
        private_keys = {item['subject_id'], *keys, *ed, *icu}
        mask = re.compile(r'(?<!\w)(?:'+'|'.join(re.escape(x) for x in sorted(private_keys, key=len, reverse=True))+r')(?!\w)')
        dates = re.compile(r'(?<!\d)\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?(?!\d)')
        def scrub(text):
            text = mask.sub('[本地标识已隐藏]', str(text))
            def replace(m):
                try:
                    seconds = relative(m[0])
                    return f'[相对第{int(seconds//86400)}天]'
                except ValueError:
                    return '[日期]'
            return dates.sub(replace, text)
        encounters = []
        for key in keys:
            v = visits[key]
            encounters.append(dict(id=aliases[key], start=relative(visit_start(v)), end=relative(v.end),
                kind='住院' if v.hadm else '独立急诊', admission_interval=[relative(v.start), relative(v.end)] if v.hadm else None,
                ed_intervals=[[relative(e['intime']), relative(e['outtime'])] for e in v.ed],
                icu_intervals=[[relative(r['intime']), relative(r['outtime'])] for r in icu.values() if r['hadm_id']==key]))
        events, notes, coverage = [], [], {}
        by_visit = Counter()
        sourcefile = folder/'sources.jsonl.gz'
        with gzip.open(sourcefile, 'wt', encoding='utf-8') as stream:
            for table in sorted(n.removesuffix('.csv.gz') for n in archive.namelist() if n.endswith('.csv.gz')):
                count = 0
                for count, row in enumerate(rows(archive, table), 1):
                    if row.get('subject_id', item['subject_id']) != item['subject_id']:
                        raise ValueError('patient ownership mismatch')
                    sid = table+':'+str(count)
                    stream.write(json.dumps(dict(id=sid,table=table,row_number=count,row_sha256=hashlib.sha256(canonical(row).encode()).hexdigest(),payload=row),ensure_ascii=False)+'\n')
                    if table in NON_EVENTS:
                        continue
                    temporal_data = temporal(table, row, ed)
                    key, why = attach(row, table, visits, ed, icu)
                    ev = dict(id=sid, source_ref=sid, source_table=table, row_number=count,
                              visit_id=aliases.get(key), linkage=why, **temporal_data)
                    for field in ('event_at','event_end','available_at'):
                        ev[field] = relative(ev[field])
                    ev['label'] = scrub(next((row[k] for k in ('drug','medication','test_name','spec_type_desc','result_name','order_subtype','short_description','event_txt','icd_code','itemid') if row.get(k)), table))
                    glossary = diagnoses if table=='hosp/diagnoses_icd' else procedures if table=='hosp/procedures_icd' else {}
                    if row.get('icd_code'):
                        ev['label'] = scrub(glossary.get((row['icd_code'],row.get('icd_version')),ev['label']))
                    if row.get('itemid'):
                        ev['label'] = scrub((icu_labels if table.startswith('icu/') else lab_labels).get(row['itemid'],ev['label']))
                    ev['value'] = scrub(row.get('value') or row.get('dose_val_rx') or row.get('result_value') or '')
                    ev['unit'] = scrub(row.get('valueuom') or row.get('dose_unit_rx') or '')
                    ev['status'] = scrub(row.get('event_txt') or row.get('transaction_type') or '')
                    events.append(ev)
                    by_visit[ev['visit_id'] or 'patient_level'] += 1
                    if table in ('note/radiology','note/discharge'):
                        notes.append(dict(**ev, text=scrub(row.get('text',''))))
                coverage[table] = count
        events.sort(key=lambda e: (e['event_at'] is None, e['event_at'] or 0, e['id']))
        # Honest compact display: first/last 3 per source and encounter; full detail stays in events_file.
        groups = {}
        for event in events:
            if not event['source_table'].startswith('note/'):
                groups.setdefault((event['visit_id'],event['source_table']),[]).append(event)
        preview_ids = {e['id'] for group in groups.values() for e in group[:3]+group[-3:]}
        eventfile = folder/'events.jsonl.gz'
        with gzip.open(eventfile,'wt',encoding='utf-8') as stream:
            for event in events:
                stream.write(json.dumps(event,ensure_ascii=False)+'\n')
        result = dict(schema_version='trajectory-v1', case=case, view='retrospective_research_only',
            scope='提供患者包内全部可识别就诊、所有来源行与全部非字典/关联明细的临床事件；非院外完整病史',
            time_unit='seconds_from_midnight_of_first_encounter_day',
            time_encoding='integer or fractional relative seconds; subsecond timestamps are not truncated; HTML summaries show minutes',
            encounters=encounters, notes=notes, coverage=coverage,
            event_preview=[e for e in events if e['id'] in preview_ids],
            event_preview_policy='每次就诊/每类来源首末各3条，去重；仅展示抽样，全部临床事件在events_file，原值在source_file',
            event_count=len(events), source_row_count=sum(coverage.values()), events_by_visit=dict(by_visit),
            unknown_event_time=sum(e['event_at'] is None for e in events),
            unknown_release_time=sum(not e['availability_verified'] for e in events),
            source_file='sources.jsonl.gz', events_file='events.jsonl.gz',
            excluded_event_tables=sorted(NON_EVENTS & set(coverage)),
            files={'sources.jsonl.gz':digest(sourcefile),'events.jsonl.gz':digest(eventfile)},
            manifest=dict(package_sha256=digest(package),builder_sha256=digest(Path(__file__)),
                          screening_assignment_sha256=digest(root/'local_work/screening/sample.csv'),
                          assignment_source='local_work/exploration/cases.json' if case.startswith('PE-R') else 'local_work/screening/sample.csv',
                          assignment_sha256=digest(root/('local_work/exploration/cases.json' if case.startswith('PE-R') else 'local_work/screening/sample.csv')),
                          source_access='本地受限原始行可包含真实MIMIC标识与绝对日期，禁止公开分发',
                          decision_rule='仅可用时间已核实、event_at <= available_at <= clock且available_at < cutoff；未知发布/事后编码不进入严格决策视图'))
    from .export import render
    (folder/'trajectory.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    (folder/'index.html').write_text(render(result))
    for path in folder.iterdir():
        if path.is_file():
            path.chmod(0o600)
    return dict(case=case, encounters=len(encounters),events=len(events),source_rows=sum(coverage.values()),output=str(folder))


def decision_events(folder, clock, cutoff, visit_id=None, current_only=False):
    """Strict evidence view; never equate source presence with publication."""
    if current_only and not visit_id:
        raise ValueError('current_only requires an assigned visit alias')
    with gzip.open(Path(folder)/'events.jsonl.gz','rt',encoding='utf-8') as stream:
        for line in stream:
            e=json.loads(line)
            if current_only and e['visit_id'] != visit_id:
                continue
            if (e['availability_verified'] and e['event_at'] is not None and
                e['event_at'] <= e['available_at'] <= clock and e['available_at'] < cutoff):
                yield e
