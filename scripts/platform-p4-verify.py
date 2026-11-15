"""Read-only P4 reconciliation against the legacy registry on the stand DB.

Run with stand.env loaded and PGOPTIONS='-c default_transaction_read_only=on'.
Never calls marketplace connectors. Only the output argument is written.
"""
import argparse
import json
import os
from pathlib import Path
import random
import sys
from decimal import Decimal
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps.api.main import app  # register all models, without starting its lifespan
from apps.api.local_account_models import LocalAccount
from apps.api.services import platform_products, platform_core, platform_snapshots, workspace_v2, money_v2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    url = os.environ['DATABASE_URL']
    if 'stand' not in (make_url(url).database or '').lower():
        raise SystemExit('Only stand DB is allowed')
    engine = create_engine(url)
    with Session(engine) as db:
        assert db.scalar(text('SHOW transaction_read_only')) == 'on'
        account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
        user = platform_snapshots.current_actor(db, 'local:'+account.id, account.tenant_id)
        window = platform_core.period(db=db, user=user)
        legacy = workspace_v2.products(db, user, window.since, window.until, limit=100000)
        new = platform_products.listing(db, user, limit=100000)
        old_rows = {r['id']: r for r in legacy['items']}
        new_rows = {r['id']: r for r in new['items']}
        financial = {r['id']: r for r in money_v2.finance(db, user, window.since, window.until)['products'] if r['id']}
        sample = random.Random(4).sample(sorted(old_rows.keys() & new_rows.keys()), min(10, len(old_rows.keys() & new_rows.keys())))
        checks = []
        for identity in sample:
            old, current = old_rows[identity], new_rows[identity]
            revenue = current['revenue']['value']
            known = current['revenue']['known_value']
            expected = financial.get(identity, {}).get('revenue')
            checks.append({'code': current['code'], 'id': identity,
                'old_revenue': str(old.get('revenue')) if old.get('revenue') is not None else None,
                'new_revenue': revenue, 'new_revenue_known': known, 'new_revenue_reason': current['revenue']['reason'],
                'finance_revenue': expected,
                'old_units': old['units'], 'new_units': current['units']['value'], 'new_units_known': current['units']['known_value'],
                'old_revenue_matches': revenue is not None and Decimal(revenue) == Decimal(old['revenue']),
                'financial_revenue_matches': known is not None and expected is not None and Decimal(known) == Decimal(expected),
                'units_match': current['units']['known_value'] is not None and Decimal(current['units']['known_value']) == Decimal(old['units'])})
        result = {'period': {'since': str(window.since), 'until': str(window.until)},
            'read_only': True, 'random_seed': 4, 'old_count': len(old_rows), 'new_count': len(new_rows),
            'missing_ids': sorted(old_rows.keys() - new_rows.keys()), 'extra_ids': sorted(new_rows.keys() - old_rows.keys()),
            'checks': checks}
    engine.dispose()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({'old_count': result['old_count'], 'new_count': result['new_count'],
        'missing': len(result['missing_ids']), 'units_match': sum(r['units_match'] for r in checks),
        'financial_revenue_matches': sum(r['financial_revenue_matches'] for r in checks),
        'old_revenue_matches': sum(r['old_revenue_matches'] for r in checks)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
