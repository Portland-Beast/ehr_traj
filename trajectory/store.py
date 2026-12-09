"""Lossless local source store. Unknown availability never becomes prospective evidence."""
import csv
import gzip
import hashlib
import json
import sqlite3
import zlib
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / 'local_work/trajectory/records.sqlite3'

def pack(value):
    return zlib.compress(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode())

def unpack(value):
    return json.loads(zlib.decompress(value))

def instant(value):
    if not value:
        return None
    return datetime.fromisoformat(value).isoformat(sep=' ')

def timing(table, row, ed):
    """Return event, available, policy. No final diagnoses dated at admission."""
    if table in {'hosp/diagnoses_icd','ed/diagnosis','hosp/drgcodes'}:
        return None, None, 'retrospective_code_unknown_release'
    if table == 'ed/triage':
        stay = ed.get(row.get('stay_id'), {})
        return instant(stay.get('intime')), instant(stay.get('outtime')), 'ed_interval_upper_bound'
    if table in {'note/discharge','note/radiology','hosp/labevents','hosp/emar','hosp/microbiologyevents'} or table.startswith('icu/'):
        event = instant(row.get('charttime') or row.get('starttime'))
        release = instant(row.get('storetime'))
        return event, max(event, release) if event and release else None, 'chart_and_store' if event and release else 'unknown_release'
    columns = {'hosp/poe':'ordertime','hosp/pharmacy':'entertime','ed/vitalsign':'charttime',
               'ed/medrecon':'charttime','ed/pyxis':'charttime','hosp/services':'transfertime'}
    if table in columns:
        at = instant(row.get(columns[table]))
        return at, at, columns[table]
    return instant(row.get('charttime') or row.get('starttime')), None, 'unknown_release'

def connect(path=DEFAULT_DB):
    db = sqlite3.connect('file:' + str(Path(path).resolve()) + '?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    return db

def ingest(source, destination=DEFAULT_DB):
    source, destination = Path(source), Path(destination)
    if destination.exists():
        raise ValueError('destination exists; choose a new database to preserve previous runs')
    destination.parent.mkdir(parents=True, exist_ok=True)
    assigned = list(csv.DictReader((source/'assigned_patients.csv').open(encoding='utf-8-sig')))
    expected = {r['bundle_filename']: r for r in assigned}
    actual = {p.name for p in (source/'patient_packages').glob('*.zip')}
    if actual != set(expected):
        raise ValueError('assignment/package mismatch')
    db = sqlite3.connect(destination)
    destination.chmod(0o600)
    db.executescript('''
      CREATE TABLE assets(path TEXT PRIMARY KEY, sha256 TEXT NOT NULL, content BLOB NOT NULL);
      CREATE TABLE patients(patient TEXT PRIMARY KEY, bundle TEXT, sha256 TEXT);
      CREATE TABLE visits(patient TEXT, visit TEXT, start_at TEXT, end_at TEXT, PRIMARY KEY(patient,visit));
      CREATE TABLE tables(patient TEXT, name TEXT, row_count INTEGER, columns_json TEXT, PRIMARY KEY(patient,name));
      CREATE TABLE records(id TEXT PRIMARY KEY, patient TEXT, visit TEXT, source TEXT, row_number INTEGER,
        event_at TEXT, available_at TEXT, time_policy TEXT, payload BLOB NOT NULL);
      CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT);
      INSERT INTO metadata VALUES ('status','building');
    ''')
    try:
        for path in sorted(source.iterdir()):
            if path.is_file() and path.name != '.DS_Store':
                content = path.read_bytes()
                db.execute('INSERT INTO assets VALUES (?,?,?)',(path.name,hashlib.sha256(content).hexdigest(),zlib.compress(content)))
        for slot in assigned:
            path = source/'patient_packages'/slot['bundle_filename']
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != slot['sha256']:
                raise ValueError('bundle checksum mismatch')
            patient = slot['subject_id']
            with ZipFile(path) as archive:
                def read(table):
                    with gzip.open(archive.open(table+'.csv.gz'), 'rt', newline='') as stream:
                        yield from csv.DictReader(stream)
                ed = {r['stay_id']:r for r in read('ed/edstays')}
                icu = {r['stay_id']:r for r in read('icu/icustays')}
                from screening.screen_candidates import visits_for, visit_start
                visits = visits_for(archive)
                for visit, v in visits.items():
                    db.execute('INSERT INTO visits VALUES (?,?,?,?)',(patient,visit,instant(visit_start(v)),instant(v.end)))
                for member in sorted(archive.namelist()):
                    if not member.endswith('.csv.gz'):
                        content = archive.read(member)
                        db.execute('INSERT INTO assets VALUES (?,?,?)',(path.name+'/'+member,hashlib.sha256(content).hexdigest(),zlib.compress(content)))
                        continue
                    table = member.removesuffix('.csv.gz')
                    with gzip.open(archive.open(member),'rt',newline='') as stream:
                        reader = csv.DictReader(stream)
                        count = 0
                        batch = []
                        for count, row in enumerate(reader,1):
                            if row.get('subject_id',patient) != patient:
                                raise ValueError('source ownership mismatch')
                            stay = row.get('stay_id')
                            visit = row.get('hadm_id') or ed.get(stay,{}).get('hadm_id') or icu.get(stay,{}).get('hadm_id')
                            if not visit and stay in ed:
                                visit = 'ED-'+stay
                            event, release, policy = timing(table,row,ed)
                            ident = f'{patient}/{table}/{count}'
                            batch.append((ident,patient,visit,table,count,event,release,policy,pack(row)))
                            if len(batch)>=2000:
                                db.executemany('INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?)',batch); batch=[]
                        db.executemany('INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?)',batch)
                        db.execute('INSERT INTO tables VALUES (?,?,?,?)',(patient,table,count,json.dumps(reader.fieldnames)))
                db.execute('INSERT INTO patients VALUES (?,?,?)',(patient,path.name,digest))
                db.commit()
        db.executescript('''CREATE INDEX by_patient_source ON records(patient,source);
          CREATE INDEX by_visit_time ON records(patient,visit,available_at);
          UPDATE metadata SET value='ready' WHERE key='status';''')
        db.commit()
        return {'patients':len(assigned),'records':db.execute('SELECT count(*) FROM records').fetchone()[0]}
    finally:
        db.close()

def ready(db):
    if db.execute("SELECT value FROM metadata WHERE key='status'").fetchone()[0] != 'ready':
        raise ValueError('incomplete ingestion')

def records(db, patient, *, visit=None, cutoff=None, source=None, current_only=False):
    clauses, values = ['patient=?'], [patient]
    if visit is not None and current_only:
        clauses.append('visit=?'); values.append(visit)
    if cutoff:
        cutoff = instant(cutoff)
        clauses.extend(['available_at IS NOT NULL','event_at IS NOT NULL','available_at < ?','event_at < ?'])
        values.extend([cutoff,cutoff])
    if source:
        clauses.append('source=?'); values.append(source)
    for r in db.execute('SELECT * FROM records WHERE '+' AND '.join(clauses)+' ORDER BY event_at,id',values):
        yield dict(r, payload=unpack(r['payload']))
