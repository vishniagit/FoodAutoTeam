"""Backfill historical SKU aliases after Alembic upgrade. Dry-run by default."""
import argparse
import os
from pathlib import Path
import sys

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps.api.database import require_current_schema
from apps.api.services.catalog_codes import backfill_from_audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    url = os.getenv('DATABASE_URL')
    if not url:
        parser.error('Задайте DATABASE_URL явно')
    engine = create_engine(url)
    try:
        require_current_schema(engine)
        with Session(engine) as db:
            added = backfill_from_audit(db, args.tenant)
            if args.apply:
                db.commit()
            else:
                db.rollback()
            print(f'{"Добавлено" if args.apply else "Будет добавлено"} старых кодов: {len(added)}')
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
