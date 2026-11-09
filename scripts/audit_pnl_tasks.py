"""Read-only, aggregate evidence for the C1–C6 P&L work; never prints credentials."""
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import sys
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from apps.api.calculation_models import CalculationSourceRow as Source
from apps.api.services.cash_import import normalize


def main():
    config = {}
    for line in (ROOT / '.env.database').read_text().splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, value = line.split('=', 1); config[key.strip()] = value.strip().strip('"\'')
    engine = create_engine(config['DATABASE_URL'], hide_parameters=True)
    result = {'read_only': True, 'ym_october': [], 'sales_source': []}
    with Session(engine) as db:
        db.connection().exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        result['schema'] = db.scalar(text('SELECT version_num FROM alembic_version'))
        groups = defaultdict(lambda: {'count': 0, 'amount': 0, 'raw_keys': set()})
        for fact in db.scalars(select(Fact).join(Account, (Account.id == Fact.account_id) & (Account.tenant_id == Fact.tenant_id))
                .where(Fact.tenant_id == 'demo', Account.provider == 'ym', Fact.kind == 'finance',
                       Fact.day >= date(2026, 10, 1), Fact.day <= date(2026, 10, 31))):
            key = (fact.category, fact.raw.get('_sheet', ''))
            item = groups[key]; item['count'] += 1; item['amount'] += fact.amount or 0
            item['raw_keys'].update(fact.raw.keys())
        result['ym_october'] = [{'category': category, 'sheet': sheet, 'count': item['count'],
            'amount': str(item['amount']), 'raw_keys': sorted(item['raw_keys'])}
            for (category, sheet), item in sorted(groups.items())]
        from apps.api.services.money_v2 import finance
        financial = finance(db, {'id': 'system:read-only-pnl-audit', 'roles': ['admin'], 'tenant_id': 'demo', 'demo': False},
                            date(2026, 10, 1), date(2026, 10, 31), provider='ym')
        result['ym_classified'] = [{'lines': p['lines'], 'fees': p['fees'], 'unknown': p['unknown']} for p in financial['providers']]
        for row in db.scalars(select(Source).where(Source.tenant_id == 'demo', Source.sheet == 'план затрат').order_by(Source.source_line)):
            raw = row.payload.get('raw', {})
            if row.source_line <= 2 or any('общие продажи' in normalize(v) for v in raw.values()):
                result['sales_source'].append({'document': row.import_id, 'line': row.source_line,
                    'raw': raw, 'formulas': row.payload.get('formulas', {})})
    engine.dispose()
    target = ROOT / 'artifacts/pnl-c1-c6-20261108/source-audit.json'
    if target.exists() and not target.with_name('source-audit-before.json').exists():target.with_name('source-audit-before.json').write_bytes(target.read_bytes())
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'schema': result['schema'], 'ym_october': result['ym_october'],
                      'ym_classified': result['ym_classified'], 'sales_documents': sorted({r['document'] for r in result['sales_source']})}, ensure_ascii=False))


if __name__ == '__main__': main()
