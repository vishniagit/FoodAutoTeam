"""python -m apps.api.tools.import_assortment --tenant demo --dry-run"""
import argparse
import json
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from ..database import require_current_schema
from ..services.assortment import import_assortment


def main():
    parser = argparse.ArgumentParser(description='Import marketplace assortment without external API calls')
    parser.add_argument('--tenant', default=os.getenv('MARKETPLACE_TENANT_ID'))
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--archive-demo', action='store_true')
    parser.add_argument('--report', help='Write JSON report to this file')
    args = parser.parse_args()
    if not args.tenant: parser.error('--tenant or MARKETPLACE_TENANT_ID is required')
    engine = create_engine(os.getenv('DATABASE_URL','sqlite:///./slimteam.db'))
    require_current_schema(engine)
    with Session(engine) as db:
        try:
            report = import_assortment(db,args.tenant,archive_demo=args.archive_demo)
            report['dry_run'] = args.dry_run
            if args.dry_run: db.rollback()
            else: db.commit()
        except Exception:
            db.rollback(); raise
    engine.dispose()
    output = json.dumps(report,ensure_ascii=False,indent=2)
    if args.report:
        from pathlib import Path
        Path(args.report).write_text(output+'\n')
    print(output)


if __name__ == '__main__': main()
