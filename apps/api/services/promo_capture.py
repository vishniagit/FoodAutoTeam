"""Schedule and publish complete sides of marketplace promotion snapshots."""
from datetime import timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from . import calc_settings
from sqlalchemy import delete, insert, select

from ..connectors.http import ResponseError
from ..marketplace_work_models import MarketplaceFact as Fact, MarketplacePage as Page, MarketplacePromoItem as Item
from ..models import now
from .audit import log
from .promos_v2 import moment

INTERVALS = {'wb': 61, 'ozon': 360}
CENT = Decimal('.01')
SYSTEM = 'system:marketplace-sync'


def utc(value):
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def dates(raw):
    return utc(moment(raw.get('startDateTime'))), utc(moment(raw.get('endDateTime')))


def item_scope(account, promo_id):
    return (Item.tenant_id == account.tenant_id, Item.account_id == account.id,
            Item.provider == account.provider, Item.promo_id == promo_id)


def promo_facts(db, account):
    return db.scalars(select(Fact).where(
        Fact.tenant_id == account.tenant_id, Fact.account_id == account.id, Fact.kind == 'promos'))


def prepare(db, stream, account, at):
    state = stream.promo_state or {}
    sides, waiting = [], []
    interval = stream.interval_minutes
    if account.provider == 'ozon':
        hours = calc_settings.get(db, account.tenant_id, 'prices.ozon_promo_hours', account.provider)
        # An explicitly slower synchronization schedule remains authoritative.
        interval = max(interval, hours * 60)
    days = calc_settings.get(db, account.tenant_id, 'prices.wb_promo_days', account.provider) if account.provider == 'wb' else None
    for fact in promo_facts(db, account):
        raw = fact.raw or {}
        start, end = dates(raw)
        if not start or not end or end <= at or not fact.source_id.isascii() or not fact.source_id.isdecimal() or int(fact.source_id) <= 0:
            continue
        if account.provider == 'wb' and (raw.get('type') != 'regular' or start > at + timedelta(days=days)):
            continue
        meta = {'promo_id': fact.source_id, 'promo_type': str(raw.get('type') or '')[:60],
                'starts_at': start.isoformat(), 'ends_at': end.isoformat()}
        record = promo_state(stream, fact)
        if record.get('unavailable'):
            continue
        for joined in (True, False):
            freshness = moment(record.get(side_key(joined)))
            if account.provider == 'ozon' and freshness:
                due = freshness + timedelta(minutes=interval)
                if due > at:
                    waiting.append(due)
                    continue
            sides.append((start > at, start, fact.source_id, not joined, {**meta, 'in_action': joined}))
    ordered = [entry[-1] for entry in sorted(sides, key=lambda entry: entry[:-1])]
    if ordered:
        if account.provider == 'wb':
            cursor = state.get('cursor')
            for index, side in enumerate(ordered):
                if cursor == [side['promo_id'], side['in_action']]:
                    return ordered[(index + 1) % len(ordered)], None
        return ordered[0], None
    return None, min(waiting, default=at + timedelta(minutes=interval))


def side_key(joined):
    return 'joined_at' if joined else 'candidates_at'


def promo_state(stream, fact):
    record = ((stream.promo_state or {}).get('promos') or {}).get(fact.source_id, {}) if stream else {}
    start, end = dates(fact.raw or {})
    kind = str((fact.raw or {}).get('type') or '')[:60]
    if start and end and (record.get('starts_at'), record.get('ends_at'), record.get('promo_type')) == (start.isoformat(), end.isoformat(), kind):
        return record
    return {}


def decimal(value, *, maximum):
    if value is None or value == '':
        return None
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or not 0 <= amount <= maximum:
            raise InvalidOperation
        return amount.quantize(CENT, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise ResponseError('invalid_promo_money') from None


def ozon_money(raw, key):
    value = raw.get(key)
    if value is None:
        return None, None
    if not isinstance(value, dict) or not isinstance(value.get('amount'), str):
        raise ResponseError('invalid_ozon_promo_money')
    currency = value.get('currency')
    if not isinstance(currency, str) or len(currency) != 3 or not currency.isascii() or not currency.isalpha():
        raise ResponseError('invalid_promo_currency')
    return decimal(value['amount'], maximum=10**13), currency.upper()


def normalized(provider, raw, joined):
    identity = raw.get('id')
    if type(identity) is not int or not 0 < identity < 10**20:
        raise ResponseError('invalid_promo_product_id')
    if provider == 'wb':
        if raw.get('inAction') is not joined:
            raise ResponseError('invalid_promo_participation')
        price, planned, currency = raw.get('price'), raw.get('planPrice'), raw.get('currencyCode')
        discount, plan_discount = (decimal(raw.get(key), maximum=100) for key in ('discount', 'planDiscount'))
    else:
        price, price_currency = ozon_money(raw, 'price')
        planned, action_currency = ozon_money(raw, 'action_price')
        _, maximum_currency = ozon_money(raw, 'max_action_price')
        for key in ('alert_max_action_price', 'marketplace_seller_price', 'min_seller_price'):
            ozon_money(raw, key)
        currency = action_currency or price_currency or maximum_currency
        if action_currency and price_currency and action_currency != price_currency:
            raise ResponseError('mixed_promo_currencies')
        discount = plan_discount = None
    if currency is not None and (not isinstance(currency, str) or len(currency) != 3 or not currency.isascii() or not currency.isalpha()):
        raise ResponseError('invalid_promo_currency')
    return {'external_sku': str(identity), 'price': decimal(price, maximum=10**13),
            'plan_price': decimal(planned, maximum=10**13), 'currency': currency.upper() if currency else None,
            'discount': discount, 'plan_discount': plan_discount, 'raw': raw}


def publish(db, account, stream, job):
    checkpoint = job.checkpoint
    promo_id, joined = checkpoint['promo_id'], checkpoint['in_action']
    scope = item_scope(account, promo_id)
    start, end = (moment(checkpoint[key]) for key in ('starts_at', 'ends_at'))
    at = now()
    observed_at = utc(moment(checkpoint.get('captured_at'))) or at
    fact = db.scalar(select(Fact).where(Fact.tenant_id == account.tenant_id, Fact.account_id == account.id,
                                        Fact.kind == 'promos', Fact.source_id == promo_id))
    if not fact or end <= at or dates(fact.raw or {}) != (start, end) or str((fact.raw or {}).get('type') or '')[:60] != checkpoint['promo_type']:
        # The calendar may change while a multi-page capture is in progress.
        job.result = {'promo_id': promo_id, 'items': 0, 'skipped': True}
        return
    record = promo_state(stream, fact)
    latest_observation = max((stamp for key in ('joined_at', 'candidates_at', 'unavailable_at')
                              if (stamp := moment(record.get(key)))), default=observed_at)
    if latest_observation > observed_at:
        job.result = {'promo_id': promo_id, 'items': 0, 'skipped': True}
        return
    unavailable = checkpoint.get('unavailable', False)
    count = 0
    if unavailable:
        db.execute(delete(Item).where(*scope))
    else:
        db.execute(delete(Item).where(*scope, Item.in_action == joined))
        common = dict(tenant_id=account.tenant_id, account_id=account.id, provider=account.provider, promo_id=promo_id,
                      in_action=joined, captured_at=observed_at, promo_type=checkpoint['promo_type'], starts_at=start, ends_at=end)
        pages = select(Page.payload).where(Page.tenant_id == job.tenant_id, Page.job_id == job.id).order_by(Page.number)
        seen = set()
        for page in db.scalars(pages.execution_options(yield_per=10)):
            batch = []
            for raw in page:
                row = normalized(account.provider, raw, joined)
                identity = row['external_sku']
                if identity not in seen:
                    seen.add(identity)
                    batch.append({**common, **row})
            # A SKU can move between lists while the two sides are being read.
            # The most recent completed observation owns that SKU.
            if batch:
                db.execute(delete(Item).where(*scope, Item.external_sku.in_([row['external_sku'] for row in batch])))
                db.execute(insert(Item), batch)
                count += len(batch)
    db.execute(delete(Item).where(Item.tenant_id == account.tenant_id, Item.account_id == account.id, Item.ends_at <= at))
    state = stream.promo_state or {}
    latest = {fact.source_id for fact in promo_facts(db, account)}
    promos = {identity: record for identity, record in (state.get('promos') or {}).items() if identity in latest}
    dates_record = {key: checkpoint[key] for key in ('starts_at', 'ends_at', 'promo_type')}
    if unavailable:
        record = {**dates_record, 'unavailable': True, 'unavailable_at': observed_at.isoformat()}
    else:
        record = {**record, **dates_record, side_key(joined): observed_at.isoformat()}
        stream.last_success_at = max(utc(stream.last_success_at) or observed_at, observed_at)
    promos[promo_id] = record
    stream.promo_state = {'cursor': [promo_id, joined], 'promos': promos}
    if stream.enabled:
        stream.next_run_at = at + timedelta(minutes=stream.interval_minutes if account.provider == 'wb' else 0)
    job.result = {'promo_id': promo_id, 'in_action': joined, 'items': count, 'unavailable': unavailable}
    log(db, {'tenant_id': account.tenant_id, 'id': SYSTEM}, 'marketplace.promo_items_captured',
        {'account_id': account.id, 'provider': account.provider, **job.result})
