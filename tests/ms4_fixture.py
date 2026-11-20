"""Local promotion calendar and source pages shared by API and browser checks."""
import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer
from apps.api.marketplace_work_models import MarketplacePage as Page, MarketplaceStream as Stream
from apps.api.models import now
from apps.api.services import marketplace_work as work, promo_capture
from tests.ms2_fixture import seed as seed_economics

SOURCE = json.loads((Path(__file__).parent / 'fixtures/ms4_promo_items.json').read_text())
WB_NAME = 'Скидки к празднику для покупателей всей страны на фруктовый мармелад и чай в подарочных наборах'
OZON_NAME = 'Промокод Ozon на мармелад, чай и подарочные наборы для покупателей в первые дни зимнего сезона'


def add_promo(db, account, identity, source_id, name, *, days=-1, kind='regular'):
    at = now()
    start, end = at + timedelta(days=days), at + timedelta(days=days + 20)
    fact = Fact(id=identity, tenant_id=account.tenant_id, account_id=account.id, kind='promos',
                source_id=str(source_id), external_sku='', day=start.date(), category=kind,
                raw={'id': source_id, 'type': kind, 'name': name, 'startDateTime': start.isoformat(), 'endDateTime': end.isoformat()},
                payload_hash=identity, job_id='ms4-fixture')
    db.add(fact)
    return fact


def stream(db, account, kind='promo_items', *, enabled=False):
    row = db.scalar(select(Stream).where(Stream.tenant_id == account.tenant_id, Stream.account_id == account.id, Stream.kind == kind))
    if row is None:
        row = Stream(tenant_id=account.tenant_id, account_id=account.id, kind=kind,
                     enabled=enabled, interval_minutes=work.minimum_interval(account.provider, kind))
        db.add(row)
        db.flush()
    return row


def capture(db, account, fact, joined, pages, *, unavailable=False, captured_at=None):
    sync = stream(db, account, enabled=True)
    start, end = promo_capture.dates(fact.raw)
    job, created = work.enqueue(db, sync, now().date(), now().date())
    assert created
    job.checkpoint = {'promo_id': fact.source_id, 'promo_type': fact.raw['type'], 'in_action': joined,
                      'starts_at': start.isoformat(), 'ends_at': end.isoformat(), 'unavailable': unavailable}
    if captured_at is not None:
        job.checkpoint = {**job.checkpoint, 'captured_at': captured_at.isoformat()}
    for index, rows in enumerate(pages, 1):
        db.add(Page(tenant_id=job.tenant_id, job_id=job.id, number=index, request_cursor={}, next_cursor={},
                    payload=rows, payload_hash=work.digest(rows)))
    db.flush()
    work.finish_capture(db, job, account)


def seed(db, tenant='one', wb='account', external='42'):
    seed_economics(db, tenant=tenant, wb=wb, external=external)
    db.flush()
    wb_account = db.get(Account, wb)
    ozon = db.scalar(select(Account).where(Account.tenant_id == tenant, Account.provider == 'ozon'))
    db.add(Offer(tenant_id=tenant, account_id=ozon.id, external_sku='401', product_id='2001',
                 article='SKU', sku_id='sku', unit_factor=1, confirmed_by='fixture'))
    db.add(Fact(id='ms4-ozon-price', tenant_id=tenant, account_id=ozon.id, kind='prices', source_id='401',
                external_sku='401', day=now().date(), category='price', amount='110.00',
                raw={'price': {'price': '110.00'}, 'product_id': 2001}, payload_hash='ms4-price', job_id='ms4-fixture'))
    for identity in ('ms2-promo-wb', 'ms2-promo-ozon'):
        db.delete(db.get(Fact, identity))
    wb_promo = add_promo(db, wb_account, 'ms4-wb', 620, WB_NAME)
    ozon_promo = add_promo(db, ozon, 'ms4-ozon', 621, OZON_NAME, kind='promocode')
    add_promo(db, wb_account, 'ms4-auto', 622, 'Автоакция WB', days=1, kind='auto')
    add_promo(db, wb_account, 'ms4-no-snapshot', 623, 'Акция без снимка', days=2)
    unavailable = add_promo(db, wb_account, 'ms4-unavailable', 624, 'Акция с ответом 422', days=3)
    db.flush()
    capture(db, wb_account, wb_promo, True, [SOURCE['wb_joined']['data']['nomenclatures']])
    capture(db, wb_account, wb_promo, False, [[{**SOURCE['wb_candidates']['data']['nomenclatures'][0], 'id': int(external)}]])
    capture(db, wb_account, unavailable, True, [[]], unavailable=True)
    capture(db, ozon, ozon_promo, True, [SOURCE['ozon_joined']['products'], SOURCE['ozon_joined_tail']['products']])
    capture(db, ozon, ozon_promo, False, [SOURCE['ozon_candidates']['products']])
