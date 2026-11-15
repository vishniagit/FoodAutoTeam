"""Read-only P34fix reconciliation. Requires stand.env and read-only PGOPTIONS."""
import argparse
from collections import defaultdict
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
import random
import sys
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps.api.main import app  # noqa: F401 -- register models, no lifespan
from apps.api.local_account_models import LocalAccount
from apps.api.marketplace_work_models import MarketplaceOffer as Offer
from apps.api.services import facts_v3, money_v2, platform_core, platform_products, platform_snapshots, workspace_v2
from check_facts import check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    engine = create_engine(os.environ['DATABASE_URL'])
    assert (engine.url.host, engine.url.port, engine.url.database) == ('127.0.0.1', 5441, 'slimteam_stand'), 'Only stand allowed'
    with Session(engine) as db:
        assert db.scalar(text('SHOW transaction_read_only')) == 'on'
        account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
        user = platform_snapshots.current_actor(db, 'local:'+account.id, account.tenant_id)
        window = platform_core.period(db=db, user=user)
        old = {r['id']: r for r in workspace_v2.products(db, user, window.since, window.until, limit=100000)['items']}
        new = {r['id']: r for r in platform_products.listing(db, user, limit=100000)['items']}
        sample = random.Random(4).sample(sorted(old.keys() & new.keys()), 10)
        rows = []
        for identity in sample:
            a, b = old[identity], new[identity]
            actual = b['revenue']['value']
            rows.append({'code': b['code'], 'legacy': str(a['revenue']), 'platform': actual,
                'difference': str(Decimal(actual)-Decimal(a['revenue'])) if actual is not None else None,
                'reason': b['revenue']['reason'], 'legacy_units': a['units'], 'platform_units': b['units']['value']})
            assert actual is None or Decimal(actual) == Decimal(a['revenue'])
        all_known = [r for identity, r in new.items() if identity in old and r['revenue']['value'] is not None]
        assert all(Decimal(r['revenue']['value']) == Decimal(old[r['id']]['revenue']) for r in all_known)
        monthly = check(db, user['tenant_id'], date(2026, 9, 1), date(2026, 10, 31))
        assert all(r['matched'] for r in monthly)
        offers = {(o.account_id, o.external_sku): o.sku_id for o in db.scalars(select(Offer).where(Offer.tenant_id == user['tenant_id']))}
        def by_sku(data, start, end):
            result = defaultdict(lambda: Decimal(0))
            for row in data['fact_rows']:
                sku = offers.get((row['account_id'], row['external_sku']))
                if sku and start <= row['day'] <= end: result[sku] += row['revenue']
            return result
        mixed = money_v2.finance(db, user, window.since, window.until, include_daily=True, by_offer=True)
        mixed_values = by_sku(mixed, window.since, window.until)
        monthly_values = defaultdict(lambda: Decimal(0))
        sources = []
        for start, end in facts_v3.months(window.since, window.until):
            data = money_v2.finance(db, user, start, end, include_daily=True, by_offer=True)
            for sku, value in by_sku(data, window.since, window.until).items(): monthly_values[sku] += value
            sources.append({'month': str(start)[:7], 'sources': {p['provider']: p['source'] for p in data['providers']}})
        differences = [{'code': r['code'], 'calendar_month_basis': str(monthly_values[identity]),
            'one_mixed_window': str(mixed_values[identity]), 'difference': str(monthly_values[identity]-mixed_values[identity])}
            for identity, r in new.items() if r['code'] in ('1206010211', '1201010228')]
        report = {'read_only': True, 'period': window.model_dump(mode='json'), 'old_count': len(old), 'new_count': len(new),
            'known_revenues_match': len(all_known), 'missing_ids': sorted(old.keys()-new.keys()), 'sample': rows,
            'p9_monthly': monthly, 'basis_differences': differences, 'monthly_sources': sources,
            'mixed_window_sources': {p['provider']: p['source'] for p in mixed['providers']},
            'stock': {'loaded': sum(r['stock']['known_value'] is not None for r in new.values()),
                      'complete_snapshot': sum(r['stock']['value'] is not None for r in new.values()),
                      'stale': sum(r['stock_stale'] for r in new.values()),
                      'examples': [{k: r[k] for k in ('code', 'stock', 'stock_as_of', 'stock_stale')}
                                   for r in new.values() if r['code'] in ('1201010228', '1206010216', '1203005106')]}}
    engine.dispose()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, default=str, indent=2)+'\n')
    print(json.dumps({'sample': len(rows), 'known_revenues_match': len(all_known), 'p9_monthly_matches': len(monthly), 'stock': report['stock']['loaded']}))


if __name__ == '__main__':
    main()
