"""Build the three selected exploration assignments without changing S01-S18."""
import json
from zipfile import ZipFile
from . import screen_candidates as source

SELECTED = {'PE-R006', 'PE-R036', 'PE-R133'}


def main():
    candidates = json.loads((source.ROOT / 'local_work/pe-reassessment/candidates.json').read_text())
    selected = {r['candidate_id']: r for r in candidates if r['candidate_id'] in SELECTED}
    if selected.keys() != SELECTED:
        raise ValueError('selected reassessment candidates missing')
    pool, _ = source.discover()
    records = []
    for ident, item in selected.items():
        candidate, = [c for c in pool if (c['sid'], c['visit']) == (item['patient'], item['visit'])]
        with ZipFile(source.PACKS / ('patient-' + candidate['sid'] + '.zip')) as archive:
            record = source.local_evidence(dict(candidate, candidate_id=ident), archive)
        record.update(exploratory=True, original_case='S10' if ident == 'PE-R006' else None)
        records.append(record)
    path = source.ROOT / 'local_work/exploration/cases.json'
    if path.exists():
        previous = json.loads(path.read_text())['records']
        binding = lambda rs: sorted((r['candidate_id'], r['patient_key'], r['visit_key'], r['anchor']) for r in rs)
        if binding(previous) != binding(records):
            raise ValueError('exploration assignment changed; preserve the old version before replacing')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'version': 1, 'records': records}, ensure_ascii=False, indent=2) + '\n')
    path.chmod(0o600)
    print('Prepared 3 exploration assignments; original screening unchanged.')


if __name__ == '__main__':
    main()
