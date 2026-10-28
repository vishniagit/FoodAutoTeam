#!/usr/bin/env python3
"""Remove confirmed example records from a working tenant, never the tenant itself.

Preview uses SELECT only. --apply deletes the selected IDs in one transaction,
preserves immutable history and records a marker that prevents future seeding.
Take a database backup first; --expected-plan can pin a reviewed preview.
"""
import argparse
from collections import defaultdict
from datetime import timedelta, timezone
from decimal import Decimal
import hashlib
import json
import os
from sqlalchemy import String, create_engine, delete, inspect, select, text
from sqlalchemy.orm import Session
from apps.api.database import require_current_schema
from apps.api.demo_workspace import DEMO_REMOVAL_ACTION
from apps.api.models import Audit, Notification, SKU, Task
from apps.api.workspace_models import BrandPreset, ContentCard, Customer, Deal, DesignAsset, FinanceLine, Idea, ImportBatch, ProductPolicy, PurchaseOrder, Quote, Supplier
from apps.api.services.audit import log

SEED_SKUS = {'ST-001': 'Гранола с миндалём', 'ST-002': 'Протеиновый батончик', 'ST-003': 'Паста из фундука',
             'ST-004': 'Кокосовые чипсы', 'ST-005': 'Чай с облепихой', 'ST-006': 'Набор полезных завтраков'}
SEED_TASKS = {
    'Утвердить упаковку новой гранолы': ('designer', 'high', 'waiting'),
    'Сверить выплату Ozon за неделю': ('finance', 'high', 'in_progress'),
    'Запросить образцы у поставщика': ('buyer', 'normal', 'open'),
    'Подготовить SEO-тексты карточек': ('marketplace_manager', 'normal', 'in_progress'),
    'Проверить маркировку партии': ('logistician', 'high', 'open'),
    'Собрать отзывы по новой линейке': ('product_manager', 'normal', 'done'),
}
# Dependants precede their parents. Historical audit/task facts remain append-only.
TARGETS = [Notification, FinanceLine, ProductPolicy, ContentCard, Quote, PurchaseOrder, Supplier,
           Deal, Customer, BrandPreset, DesignAsset, Idea, Task, SKU, ImportBatch]


def at(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def untouched(row):
    return getattr(row, 'version', 1) == 1 and at(row.updated_at)-at(row.created_at) < timedelta(seconds=1)


def seed_skus(db, tenant):
    return [row.id for row in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.code.in_(SEED_SKUS))) if SEED_SKUS[row.code] == row.name]


def plan(db, tenant):
    selected = {model.__tablename__: [] for model in TARGETS}
    def add(model, rows): selected[model.__tablename__].extend(row.id for row in rows)
    def rows(model): return db.scalars(select(model).where(model.tenant_id == tenant)).all()
    skus = set(seed_skus(db, tenant))
    selected['skus'] = sorted(skus)
    batches = rows(ImportBatch)
    finance_batches = [b for b in batches if (b.stream, b.source_key, b.payload_hash) == ('finance:demo', 'demo-week', 'demo-v03') and b.payload.get('demo') is True]
    bootstrap = [b for b in batches if (b.stream, b.source_key, b.payload_hash) == ('demo.bootstrap', 'v03', 'v03') and b.payload.get('demo') is True]
    add(ImportBatch, finance_batches+bootstrap)
    finances = db.scalars(select(FinanceLine).where(FinanceLine.tenant_id == tenant, FinanceLine.batch_id.in_([b.id for b in finance_batches]), FinanceLine.account == 'Демо')).all()
    add(FinanceLine, finances)
    seeded_products = {row.sku_id for row in finances if row.sku_id} | skus
    windows = []
    for batch in finance_batches:
        start = at(batch.created_at)
        ends = [at(b.created_at) for b in bootstrap if start <= at(b.created_at) <= start+timedelta(minutes=2)]
        windows.append((start-timedelta(seconds=1), (min(ends) if ends else start)+timedelta(seconds=2)))
    def from_run(row): return any(lo <= at(row.created_at) <= hi for lo, hi in windows)
    products = {p.id: p for p in rows(SKU)}
    policies = []
    for p in rows(ProductPolicy):
        product = products.get(p.sku_id)
        if not product or p.sku_id not in seeded_products or not untouched(p): continue
        if p.sku_id not in skus and not from_run(p): continue
        if (p.price_floor, p.price_ceiling) != ((product.price*Decimal('.8')).quantize(Decimal('.01')), (product.price*Decimal('1.2')).quantize(Decimal('.01'))): continue
        if (p.min_margin_pct,p.max_drr_pct,p.max_price_step_pct,p.lead_days,p.safety_days,p.shelf_life_days,p.is_marked,p.is_vet_controlled) != (20,15,10,14,7,180,None,None): continue
        policies.append(p)
    add(ProductPolicy, policies)
    add(ContentCard, [r for r in rows(ContentCard) if r.sku_id in seeded_products and from_run(r) and untouched(r) and r.status == 'draft' and not r.facts and
                     r.description == 'Демонстрационный черновик. Состав и характеристики требуется заполнить из подтверждённых данных.'])
    # Imported reviews have a durable source ID; they may be attached to a real SKU after reseeding.
    from apps.api.workspace_models import Review
    reviews = [r for r in rows(Review) if r.source_id == 'demo-review-v03' and r.sku_id in seeded_products and from_run(r) and untouched(r) and
               r.text == 'Хрустящий завтрак, хотелось бы упаковку побольше.' and r.rating == 4 and r.status == 'new']
    selected['reviews'] = [r.id for r in reviews]
    suppliers = [r for r in rows(Supplier) if r.name == 'Демо: Мастерская натуральных продуктов' and from_run(r) and untouched(r)]
    add(Supplier, suppliers)
    supplier_ids = {r.id for r in suppliers}
    add(Quote, [r for r in rows(Quote) if r.supplier_id in supplier_ids and from_run(r) and untouched(r) and r.source == 'Синтетическое КП для знакомства с интерфейсом'])
    add(PurchaseOrder, [r for r in rows(PurchaseOrder) if r.supplier_id in supplier_ids and from_run(r) and untouched(r) and r.status == 'draft' and not r.approved_by and
                        r.note == 'Демонстрационный заказ; поставщику не отправлен'])
    add(Customer, [r for r in rows(Customer) if r.id == 'demo-crm-customer-v06' and r.source == 'demo' and r.name == 'Демо: магазин полезных продуктов' and untouched(r)])
    add(Deal, [r for r in rows(Deal) if r.id == 'demo-crm-deal-v06' and r.customer_id in selected['crm_customers'] and r.title == 'Первая оптовая поставка гранолы · демо' and untouched(r)])
    add(BrandPreset, [r for r in rows(BrandPreset) if r.id == 'demo-brand-preset-v06' and r.name == 'Натуральная коллекция · демо' and untouched(r)])
    # Avoid loading image payloads while identifying the fixed demonstration asset.
    assets = db.execute(select(DesignAsset.id, DesignAsset.sku_id).where(DesignAsset.tenant_id == tenant, DesignAsset.id == 'demo-granola-source-v06', DesignAsset.creator == 'demo:seed')).all()
    add(DesignAsset, [r for r in assets if r.sku_id in skus])
    add(Idea, [r for r in rows(Idea) if r.title == 'Гранола с ягодами без добавленного сахара' and
               r.concept == 'Новая вариация завтрака. Сначала проверить спрос и себестоимость.' and r.status == 'draft' and untouched(r) and from_run(r)])
    # The six original tasks have no source marker. Require the full seed cohort,
    # created together, plus the original role/priority and no user assignment.
    cohorts = defaultdict(list)
    for r in db.scalars(select(Task).where(Task.tenant_id == tenant, Task.title.in_(SEED_TASKS))):
        cohorts[at(r.created_at).replace(microsecond=0)].append(r)
    tasks = []
    for cohort in cohorts.values():
        if len(cohort) != len(SEED_TASKS) or {r.title for r in cohort} != set(SEED_TASKS): continue
        for r in cohort:
            role, priority, status = SEED_TASKS[r.title]
            if r.role == role and r.priority == priority and r.status in (status, 'cancelled') and r.source == 'manual' and r.object_ref is None and r.assignee_id is None:
                tasks.append(r)
    add(Task, tasks)
    add(Notification, db.scalars(select(Notification).where(Notification.tenant_id == tenant, Notification.object_ref.in_([r.id for r in tasks]))).all())
    # Review precedes both the SKU and the import-batch records it originated from.
    return {name: sorted(set(ids)) for name, ids in selected.items()}


def fingerprint(selected):
    return hashlib.sha256(json.dumps(selected,sort_keys=True,separators=(',', ':')).encode()).hexdigest()


def assert_no_working_references(db, selected):
    ids = [value for values in selected.values() for value in values]
    if not ids: return
    # Check every actual table, including domains that the cleanup utility does
    # not import. A demo parent with a surviving working dependant blocks removal.
    schema = inspect(db.connection()).get_multi_columns()
    quote = db.bind.dialect.identifier_preparer.quote
    for (_, table), columns in schema.items():
        if table in ('audit', 'task_transition_facts'): continue
        for col in columns:
            name = col['name']
            if not (name.endswith('_id') or name.endswith('_ref')) or name == 'tenant_id' or not isinstance(col['type'], String): continue
            from sqlalchemy import bindparam
            condition = f'{quote(name)} in :ids'
            params = {'ids': ids}
            if selected.get(table) and any(c['name'] == 'id' for c in columns):
                condition += f' and {quote("id")} not in :removed'
                params['removed'] = selected[table]
            statement = text(f'select count(*) from {quote(table)} where {condition}').bindparams(*(bindparam(key, expanding=True) for key in params))
            if db.scalar(statement, params):
                raise ValueError(f'Working references prevent cleanup: {table}.{name}')


def remove(db, tenant, expected_plan=None):
    selected = plan(db, tenant)
    if expected_plan and fingerprint(selected) != expected_plan:
        raise ValueError('Cleanup preview has changed; inspect a fresh preview')
    assert_no_working_references(db, selected)
    from apps.api.workspace_models import Review
    models = {model.__tablename__: model for model in [*TARGETS, Review]}
    order = [model.__tablename__ for model in TARGETS]
    order.insert(order.index('skus'), 'reviews')
    counts = {}
    for name in order:
        ids = selected[name]
        counts[name] = db.execute(delete(models[name]).where(models[name].tenant_id == tenant, models[name].id.in_(ids)),
                                  execution_options={'synchronize_session': False}).rowcount if ids else 0
        if counts[name] != len(ids): raise RuntimeError('Cleanup rows changed during removal')
    if any(counts.values()) or not db.scalar(select(Audit.id).where(Audit.tenant_id == tenant, Audit.action == DEMO_REMOVAL_ACTION).limit(1)):
        log(db, {'id': 'system:demo-seed-removal', 'tenant_id': tenant}, DEMO_REMOVAL_ACTION, {'deleted': counts, 'plan_sha256': fingerprint(selected)})
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tenant', default='demo')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--expected-plan')
    args = parser.parse_args()
    database_url = os.environ.get('DATABASE_URL')
    if not database_url: parser.error('Задайте DATABASE_URL в окружении')
    engine = create_engine(database_url, hide_parameters=True)
    require_current_schema(engine)
    with Session(engine) as db:
        if args.apply:
            counts = remove(db, args.tenant, args.expected_plan)
            db.commit()
            report = {'apply': True, 'tenant': args.tenant, 'deleted': counts}
        else:
            selected = plan(db, args.tenant)
            assert_no_working_references(db, selected)
            report = {'apply': False, 'tenant': args.tenant, 'matched': {name: len(ids) for name, ids in selected.items()}, 'plan_sha256': fingerprint(selected)}
            db.rollback()
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
