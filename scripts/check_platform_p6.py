"""Reconcile P6 against the STAND only; all cost publications are rolled back.

P6_STAND_DATABASE_URL must point to 127.0.0.1:5441/slimteam_stand.
The original checklist remains unconfirmed. Complete rows are confirmed only
inside a savepoint to compare both existing cost-publication paths.
"""
import argparse
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine, func, select  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from apps.api.main import app  # noqa: E402,F401 - register core models
from apps.api.ai_table_models import AITableRow  # noqa: E402
from apps.api.ai_table_schemas import CellEdit, CostApply, CostBinding, ImportApply  # noqa: E402
from apps.api.calculation_schemas import UnitCostApplyInput  # noqa: E402
from apps.api.local_account_models import LocalAccount  # noqa: E402
from apps.api.models import Audit  # noqa: E402
from apps.api.services import ai_table_costs, ai_table_import, ai_tables, pnl, report_cache, unit_cost_upload  # noqa: E402
from apps.api.services.platform_snapshots import current_actor  # noqa: E402


def amounts(db, user, month):
    report_cache.clear()
    report = pnl.report(db, user, month)
    return {'rows': {r['code']: r['amount'] for r in report['rows']},
            'totals': {t['key']: {'amount': t['amount'], 'draft_amount': t['draft_amount'],
                                'known_count': t['known_count'], 'complete': t['complete']} for t in report['totals']}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workbook', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--month', default='2026-10')
    args = parser.parse_args()
    url = make_url(os.environ['P6_STAND_DATABASE_URL'])
    if url.host != '127.0.0.1' or url.port != 5441 or url.database != 'slimteam_stand':
        raise SystemExit('Only the documented stand database is allowed')
    content = args.workbook.read_bytes()
    parsed = ai_table_import.preview(content, args.workbook.name, 'Себестоимость SKU')
    result = {'stand': ':5441/slimteam_stand', 'production_connected': False,
              'workbook_sha256': sha256(content).hexdigest(), 'rows': parsed['row_count'],
              'source_confirmed': sum(r['cells'].get('confirmed') is True for r in parsed['preview']['rows']),
              'rounding': parsed['preview']['rounding']}
    engine = create_engine(url, isolation_level='REPEATABLE READ')
    try:
        with Session(engine) as db:
            account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
            user = current_actor(db, 'local:' + account.id, account.tenant_id)
            baseline = amounts(db, user, args.month)
            result['baseline'] = baseline
            assert baseline['totals']['net_revenue']['draft_amount'] == '9505855.01'
            assert baseline['totals']['before_tax']['draft_amount'] == '1143283.67'
            audit_before = db.scalar(select(func.count()).select_from(Audit))
            with db.begin_nested() as savepoint:
                obj = ai_table_import.apply(db, user, ImportApply(name='P6 rollback reconciliation',
                    preview=parsed['preview'], preview_hash=parsed['preview_hash']))
                rows = list(db.scalars(select(AITableRow).where(AITableRow.table_id == obj.id)))
                complete = [row for row in rows if all(type(row.cells.get(k)) is int and row.cells[k] >= 0 for k in ('purchase', 'delivery', 'packaging'))]
                ai_tables.patch_cells(db, user, obj, [CellEdit(row_id=row.id, key='confirmed', value=True, version=row.version) for row in complete])
                ai_table_costs.bind(db, user, obj, CostBinding(version=obj.version,
                    columns={key: key for key in ('sku', 'purchase', 'delivery', 'packaging', 'confirmed')}))
                effective = date.fromisoformat(args.month + '-01')
                source, skipped = ai_table_costs.inputs(db, user, obj, effective)
                preview = ai_table_costs.preview(db, user, obj, effective)
                codes = [item['code'] for item in preview['items'] if item['state'] in ('new', 'changed')]
                assert codes, 'No changed complete matched SKU to verify'
                applied = ai_table_costs.apply(db, user, obj, CostApply(effective_on=effective,
                    fingerprint=preview['fingerprint'], request_key=uuid4(), codes=codes, note='P6 rollback-only reconciliation'))
                via_table = amounts(db, user, args.month)
                result.update(temporarily_confirmed=len(complete), skipped=len(skipped), applied=applied['applied'],
                              eligible_codes=codes, table_path=via_table)
                # Independently read the checklist's cached "Итого" column via
                # the legacy two-column CSV adapter. This does not reuse P8's
                # component-summing inputs.
                csv_rows = ['Код SKU;Себестоимость']
                for row in parsed['preview']['rows']:
                    cells = row['cells']
                    if cells['sku'] in codes:
                        csv_rows.append(cells['sku'] + ';' + format(Decimal(cells['total']) / 100, '.2f'))
                from apps.api.services.calculation_import import read_file
                legacy_sheet = unit_cost_upload.detect(read_file(('\n'.join(csv_rows) + '\n').encode(), 'P6-checklist-costs.csv'))[0]
                source_body = {'sheet': legacy_sheet['name'], 'rows': legacy_sheet['rows'], 'effective_on': effective}
                result['legacy_adapter'] = 'Код SKU + Итого → CSV → unit_cost_upload.detect'
                savepoint.rollback()
            db.expire_all()
            assert amounts(db, user, args.month) == baseline
            with db.begin_nested() as savepoint:
                from apps.api.calculation_schemas import UnitCostPreviewInput
                preview_body = UnitCostPreviewInput(**source_body)
                preview = unit_cost_upload.preview(db, user, preview_body)
                unit_cost_upload.apply(db, user, UnitCostApplyInput(**source_body, name='P6 same checklist via existing service',
                    source_ref=args.workbook.name, fingerprint=preview['fingerprint'], request_key=uuid4(), codes=codes,
                    note='P6 rollback-only reconciliation'))
                via_upload = amounts(db, user, args.month)
                result['existing_upload_path'] = via_upload
                assert via_upload == via_table, 'P&L differs between publication paths'
                savepoint.rollback()
            db.expire_all()
            assert amounts(db, user, args.month) == baseline
            assert db.scalar(select(func.count()).select_from(Audit)) == audit_before
            db.rollback()
            result.update(identical_to_kopeck=True, both_savepoints_rolled_back=True, outer_transaction_rolled_back=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({key: result[key] for key in ('rows', 'source_confirmed', 'temporarily_confirmed', 'applied', 'identical_to_kopeck', 'both_savepoints_rolled_back')}))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
