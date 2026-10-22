"""Preview the saved team bank statement; --apply explicitly posts reviewed movements.

Output is aggregate metadata only. Private cells remain in the database.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from apps.api.database import require_current_schema
from apps.api.calculation_models import CalculationSourceRow as Source
from apps.api.services import cash_import, cash_ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database-env', type=Path, default=ROOT/'.env.database')
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--import-id')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    config = {}
    for line in args.database_env.read_text().splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, value = line.split('=', 1); config[key.strip()] = value.strip().strip('"\'')
    engine = create_engine(config['DATABASE_URL'], hide_parameters=True)
    try:
        require_current_schema(engine)
        user = {'id': 'system:reviewed-bank-import', 'roles': ['admin'], 'tenant_id': args.tenant, 'demo': False}
        with Session(engine) as db:
            if not args.apply and engine.dialect.name == 'postgresql': db.connection().exec_driver_sql('SET TRANSACTION READ ONLY')
            imports = list(db.scalars(select(Source.import_id).where(Source.tenant_id == args.tenant, Source.sheet == 'затраты факт').distinct()))
            identity = args.import_id or (imports[0] if len(imports) == 1 else None)
            if identity not in imports: raise ValueError('Specify one saved bank import with --import-id')
            rows = db.scalars(select(Source).where(Source.tenant_id == args.tenant, Source.import_id == identity,
                Source.sheet.in_(['затраты факт', 'план затрат', 'ДДС'])).order_by(Source.sheet, Source.source_line))
            sheets = defaultdict(list)
            for row in rows:
                formulas = row.payload.get('formulas', {})
                sheets[row.sheet].append({'r': row.source_line, 'cells': [{'cell': col+str(row.source_line), 'v': value,
                    **({'formula': formulas[col+str(row.source_line)]} if col+str(row.source_line) in formulas else {})}
                    for col, value in row.payload.get('raw', {}).items()]})
            parsed = cash_import.parse_statement({'sheets': [{'name': name, 'rows': values} for name, values in sheets.items()]}, identity)
            report = {'applied': args.apply, 'actual_operations': sum(not o.get('planned') for o in parsed['operations']),
                'monthly_plans': sum(bool(o.get('planned')) and not o.get('paid_on') for o in parsed['operations']),
                'dated_plans': sum(bool(o.get('planned')) and bool(o.get('paid_on')) for o in parsed['operations']), 'issue_rows': len(parsed['issues']),
                'balance_differences': len(parsed['balances']), 'accounts': [{'code': a['code'], 'opening_verified': a.get('opening_verified', True)} for a in parsed['accounts']]}
            if args.apply:
                preview = cash_ledger.save_preview(db, user, 'Выписка из документов команды', parsed)
                report.update(cash_ledger.apply_import(db, user, preview, preview.version)); db.commit()
            else: db.rollback()
            print(json.dumps(report, ensure_ascii=False))
    except Exception:
        # Do not serialize an SQL exception: it may contain private bound cells.
        print('Bank import failed. No source cells were printed; verify schema and import selection.', file=sys.stderr)
        raise SystemExit(1) from None
    finally: engine.dispose()


if __name__ == '__main__': main()
