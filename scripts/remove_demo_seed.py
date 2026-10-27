#!/usr/bin/env python3
"""Offline only: delete the synthetic demo records left in a production tenant.

The demo start-up seed (apps/api/main.py seed, demo_workspace, demo_design)
wrote example products ST-001…006, a «Демо:» supplier with its quote and
order, 18 finance lines, a CRM customer and deal, an idea, a content card, a
review and a brand preset into the tenant that later became the real one.
Only those exact records are matched; real data is never selected by tenant
alone. Nothing changes without --apply; with it, one transaction plus an audit
entry. Take a database backup first.
"""
import argparse
import json
import os
from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.orm import Session
from apps.api.database import require_current_schema
from apps.api.services.audit import log

SEED_SKUS = {'ST-001': 'Гранола с миндалём', 'ST-002': 'Протеиновый батончик', 'ST-003': 'Паста из фундука',
             'ST-004': 'Кокосовые чипсы', 'ST-005': 'Чай с облепихой', 'ST-006': 'Набор полезных завтраков'}

# (table, condition) in deletion order: dependants first. :t is the tenant, :skus the seed SKU ids.
TARGETS = [
    ('finance_lines', "account = 'Демо' and batch_id in (select id from import_batches where tenant_id = :t and stream = 'finance:demo')"),
    ('import_batches', "stream in ('finance:demo', 'demo.bootstrap')"),
    ('product_policies', 'sku_id in :skus'),
    ('content_cards', "sku_id in :skus and description like 'Демонстрационный%'"),
    ('reviews', "source_id = 'demo-review-v03' and sku_id in :skus"),
    ('supplier_quotes', "supplier_id in (select id from suppliers where tenant_id = :t and name like 'Демо:%')"),
    ('purchase_orders', "supplier_id in (select id from suppliers where tenant_id = :t and name like 'Демо:%') and note like 'Демонстрационный%'"),
    ('suppliers', "name like 'Демо:%'"),
    ('crm_deals', "id = 'demo-crm-deal-v06'"),
    ('crm_customers', "id = 'demo-crm-customer-v06'"),
    ('brand_presets', "id = 'demo-brand-preset-v06'"),
    ('ideas', "title = 'Гранола с ягодами без добавленного сахара' and concept like 'Новая вариация завтрака.%'"),
    ('skus', 'id in :skus'),
]


def seed_skus(db, tenant):
    rows = db.execute(text('select id, code, name from skus where tenant_id = :t and code in :codes').bindparams(
        bindparam('codes', expanding=True)), {'t': tenant, 'codes': list(SEED_SKUS)}).all()
    # A real product that happens to reuse a code keeps its own name and is left alone.
    return [r.id for r in rows if SEED_SKUS[r.code] == r.name]


def remove(db, tenant):
    skus = seed_skus(db, tenant) or ['']
    counts = {}
    for table, condition in TARGETS:
        statement = text(f'delete from {table} where tenant_id = :t and ({condition})')
        if ':skus' in condition:
            statement = statement.bindparams(bindparam('skus', expanding=True))
        counts[table] = db.execute(statement, {'t': tenant, **({'skus': skus} if ':skus' in condition else {})}).rowcount
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tenant', default='demo')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    database_url = os.environ.get('DATABASE_URL')
    if not database_url:
        parser.error('Задайте DATABASE_URL в окружении')
    engine = create_engine(database_url)
    require_current_schema(engine)
    with Session(engine) as db:
        counts = remove(db, args.tenant)
        if args.apply:
            log(db, {'id': 'system:demo-seed-removal', 'tenant_id': args.tenant}, 'demo.seed_removed', {'deleted': counts})
            db.commit()
        else:
            db.rollback()
    print(json.dumps({'apply': args.apply, 'tenant': args.tenant, 'deleted': counts}, ensure_ascii=False))


if __name__ == '__main__':
    main()
