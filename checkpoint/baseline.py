"""Freeze non-destructive provenance and the current real-data coverage."""
import csv
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from trajectory.store import connect, ready

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'local_work/checkpoint'

def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def build():
    OUT.mkdir(parents=True,exist_ok=True)
    assigned=list(csv.DictReader((ROOT/'reviewer_03/assigned_patients.csv').open(encoding='utf-8-sig')))
    sample=list(csv.DictReader((ROOT/'local_work/screening/sample.csv').open(encoding='utf-8-sig')))
    slot=next(r for r in sample if r['candidate_id']=='S11')
    allocation=next(r for r in assigned if r['subject_id']==slot['subject_id'])
    actual=digest(ROOT/'reviewer_03/patient_packages'/allocation['bundle_filename'])
    if actual!=allocation['sha256']: raise ValueError('S11 package checksum mismatch')
    with connect() as db:
        ready(db)
        coverage={name:db.execute('SELECT count(*) FROM '+table).fetchone()[0]
                  for name,table in [('patients','patients'),('visits','visits'),('records','records')]}
        coverage['source_tables']=db.execute('SELECT count(DISTINCT name) FROM tables').fetchone()[0]
    sources=['guidance/ng158.json','trajectory/store.py','trajectory/discover.py',
             'ehr_mcp/live_session.py','ehr_mcp/history_sources.py',
             'local_work/screening/sample.csv','local_work/pe-reassessment/candidates.json']
    baseline=dict(created_at=datetime.now(timezone.utc).isoformat(),scope='suspected_PE_next_test',
                  primary_case='S11',coverage=coverage,primary_package_sha256=actual,
                  code_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                  initial_worktree_status=subprocess.check_output(['git','status','--short'],cwd=ROOT,text=True),
                  source_hashes={p:digest(ROOT/p) for p in sources},
                  expected_progress=['one_real_longitudinal_trajectory','3_to_5_history_sensitive_decision_points',
                                     'one_actual_agent_workflow','report_challenges_and_next_steps'],
                  initial_references_frozen=False,formal_benchmark_ready=False,
                  annotation_candidates=['S09','S10','PE-R036'],
                  candidate_selection='Purposeful technical feasibility sample, not an unbiased evaluation cohort; independent source review pending.',
                  time_policy='strict',first_target_order_status='unverified; screening proxy is not a verified cutoff')
    path=OUT/'baseline.json'
    if path.exists():
        prior=json.loads(path.read_text())
        if prior['primary_package_sha256']!=actual: raise ValueError('baseline input changed')
        return prior
    path.write_text(json.dumps(baseline,ensure_ascii=False,indent=2)+'\n');path.chmod(0o600)
    return baseline

if __name__=='__main__':
    b=build();print(json.dumps(dict(coverage=b['coverage'],primary_case=b['primary_case'],formal_benchmark_ready=False),ensure_ascii=False))
