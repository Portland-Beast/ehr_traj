"""Local ingestion, discovery and source inspection. Outputs remain in local_work."""
import argparse
import json
from .store import DEFAULT_DB, connect, ingest, records, ready
from .discover import discover


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',default=str(DEFAULT_DB))
    sub=p.add_subparsers(dest='command',required=True)
    i=sub.add_parser('ingest');i.add_argument('--source',default='reviewer_03')
    d=sub.add_parser('discover');d.add_argument('--output',default='local_work/trajectory/candidates.jsonl')
    sub.add_parser('coverage')
    for command in ('build','check'):
        b=sub.add_parser(command); b.add_argument('--case',default='S11'); b.add_argument('--output',default='local_work/checkpoint/trajectories')
    r=sub.add_parser('records');r.add_argument('--patient',required=True);r.add_argument('--source');r.add_argument('--cutoff');r.add_argument('--limit',type=int,default=20)
    a=p.parse_args()
    if a.command=='ingest': result=ingest(a.source,a.db)
    elif a.command=='discover': result=discover(a.db,a.output)
    elif a.command=='build':
        from .builder import build
        result=build(a.case,a.output)
    elif a.command=='check':
        from pathlib import Path
        from .check_export import check
        result=check(Path(a.output)/a.case)
    elif a.command=='coverage':
        with connect(a.db) as db:
            ready(db)
            result={'patients':db.execute('SELECT count(*) FROM patients').fetchone()[0],
                    'visits':db.execute('SELECT count(*) FROM visits').fetchone()[0],
                    'assets':db.execute('SELECT count(*) FROM assets').fetchone()[0],
                    'tables':[dict(r) for r in db.execute('SELECT name,sum(row_count) AS rows,count(*) AS packages FROM tables GROUP BY name ORDER BY name')],
                    'time_policies':[dict(r) for r in db.execute('SELECT time_policy,count(*) AS rows FROM records GROUP BY time_policy')]}
    else:
        import itertools
        with connect(a.db) as db:
            ready(db);result=list(itertools.islice(records(db,a.patient,source=a.source,cutoff=a.cutoff),max(0,a.limit)))
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
