"""F3 data migration. Plan first; an explicit reviewed hash is required to apply.

F3_DATABASE_URL must point to the intended database. The default mode is read-only.
Production is never inferred from the standard application's DATABASE_URL.
"""
import argparse
import json
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from apps.api.services import task_deadline_retune as retune


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tenant',required=True)
    parser.add_argument('--report',type=Path,required=True)
    parser.add_argument('--database-kind',choices=('stand','production'),required=True)
    parser.add_argument('--apply-sha256')
    parser.add_argument('--allow-production',action='store_true')
    args=parser.parse_args()
    if args.apply_sha256 and args.database_kind=='production' and not args.allow_production:
        parser.error('Production apply requires --allow-production after owner review of the report')
    url=make_url(os.environ['F3_DATABASE_URL'])
    if args.database_kind=='stand' and url.get_backend_name()=='postgresql' and 'stand' not in (url.database or '').lower():
        parser.error('Stand mode requires a PostgreSQL database whose name contains stand')
    engine=create_engine(url)
    try:
        with Session(engine) as db:
            if not args.apply_sha256 and engine.dialect.name=='postgresql': db.execute(text('SET TRANSACTION READ ONLY'))
            if args.apply_sha256:
                expected=json.loads(args.report.read_text())
                if expected['sha256']!=args.apply_sha256 or expected['tenant_id']!=args.tenant:
                    parser.error('Reviewed report hash or tenant does not match')
                count=retune.apply(db,{'id':'migration:F3','tenant_id':args.tenant},expected)
                db.commit()
                print(f'F3: applied {count} deadlines; reviewed report {expected["sha256"]}')
            else:
                value=retune.plan(db,args.tenant)
                args.report.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
                print(f'F3: {len(value["items"])} changes proposed; sha256={value["sha256"]}')
    finally: engine.dispose()


if __name__=='__main__': main()
