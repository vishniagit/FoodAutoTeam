"""Preview or atomically apply Claude's fulfillment mapping. No outbound API calls.

DATABASE_URL must be explicitly supplied by the operator. The default target
only accepts the stand database; production requires --target production.
"""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--file', type=Path, required=True)
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--target', choices=['stand', 'production'], default='stand')
    args = parser.parse_args()
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import Session
    from apps.api.main import app  # noqa: F401 -- register metadata
    from apps.api.services.fulfillment import apply_file
    url = make_url(os.environ['DATABASE_URL'])
    if args.target == 'stand' and url.database != 'slimteam_stand' and url.get_backend_name() != 'sqlite':
        parser.error('Для стенда требуется slimteam_stand; боевой выпуск выполняет владелец с --target production')
    engine = create_engine(url)
    try:
        with Session(engine) as db:
            result = apply_file(db, args.tenant, json.loads(args.file.read_text()), apply=args.apply)
            if args.apply:
                db.commit()
            else:
                db.rollback()
            print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
