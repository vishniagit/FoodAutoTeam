"""Validated Yandex business facts. Entire captures commit atomically."""
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select

from ..connectors.http import ResponseError
from ..marketplace_work_models import MarketplaceFact as Fact
from .offer_units import confirmed_factor

MOSCOW = ZoneInfo('Europe/Moscow')
SERVICE_GROUPS = {
    'placement': 'commission', 'delivery': 'logistics', 'crossregional_delivery': 'logistics',
    'express_delivery': 'logistics', 'crossborder_delivery': 'logistics',
    'order_processing': 'logistics', 'order_intake': 'logistics', 'return_delivery': 'logistics',
    'payment_transfer': 'acquiring', 'payment_acceptance': 'acquiring', 'payment_accepting': 'acquiring',
    'product-banners': 'ads', 'reception_of_surplus': 'logistics', 'order_processing_on_warehouse': 'logistics', 'storage_of_returns': 'storage',
    'cpm-boost': 'ads', 'boost': 'ads', 'shelf': 'ads',
    'storage': 'storage', 'paid_storage': 'storage', 'paid_storage_after_01-09-26': 'storage',
    # United services report: a paid account-support service, not advertising.
    'personal_manager': 'services',
}


def timestamp(value):
    if not isinstance(value, str): raise ResponseError('invalid_yandex_date')
    for form in ('%Y-%m-%d', '%d.%m.%Y', '%d.%m.%Y %H:%M', '%Y-%m-%d %H:%M:%S'):
        try: return datetime.strptime(value, form).replace(tzinfo=MOSCOW)
        except ValueError: pass
    try:
        at = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return at.astimezone(MOSCOW) if at.tzinfo else at.replace(tzinfo=MOSCOW)
    except ValueError: raise ResponseError('invalid_yandex_date') from None


def day(value):
    return timestamp(value).date()


def integer(value, *, zero=False):
    if isinstance(value, bool) or not isinstance(value, int) or value < (0 if zero else 1):
        raise ResponseError('invalid_yandex_quantity')
    return value


def money(value):
    try:
        if isinstance(value, bool) or value is None: raise ValueError()
        amount = Decimal(str(value))
        if not amount.is_finite() or abs(amount) >= Decimal('1000000000000000') or amount != amount.quantize(Decimal('.01')):
            raise ValueError()
        return amount
    except (ValueError, InvalidOperation): raise ResponseError('invalid_yandex_money') from None


def campaign_inactive(db, job, raw):
    """A closed month without a realization report is not a data gap when the campaign sold nothing.

    Market publishes no report for a campaign/month without deliveries. The month
    counts as inactive only when orders of this account are fully loaded for the
    month and the one before it (deliveries lag orders) and none of them belongs
    to the campaign. Days before the account's first activity need no orders load.
    """
    from datetime import timedelta
    from .marketplace_work import coverage, legacy
    from ..marketplace_work_models import MarketplaceJob as Job
    try: first = date.fromisoformat(str(raw.get('_report_month'))+'-01')
    except ValueError: return False
    last = date(first.year+first.month//12, first.month%12+1, 1)-timedelta(days=1)
    if last >= legacy.today(): return False
    before = date(first.year-(first.month == 1), (first.month-2) % 12+1, 1)
    started = db.scalar(select(func.min(Fact.day)).where(Fact.tenant_id == job.tenant_id, Fact.account_id == job.account_id,
                                                         Fact.kind.in_(('orders', 'finance', 'sales'))))
    if started is None or started > last: return False
    since = max(before, started)
    orders = list(db.scalars(select(Job).where(Job.tenant_id == job.tenant_id, Job.account_id == job.account_id, Job.kind == 'orders',
                                               Job.status == 'done', Job.since <= last, Job.until >= since)))
    if not coverage(orders, since, last): return False
    campaign = identity(raw.get('_campaign_id'))
    for values in db.scalars(select(Fact.raw).where(Fact.tenant_id == job.tenant_id, Fact.account_id == job.account_id,
                                                     Fact.kind == 'orders', Fact.day >= before, Fact.day <= last)):
        values = values or {}
        if identity(values.get('_campaign_id') or values.get('campaignId')) == campaign: return False
    return True


def identity(value):
    if isinstance(value, bool) or not isinstance(value, (int, str)) or not str(value).strip() or len(str(value)) > 120:
        raise ResponseError('invalid_yandex_identity')
    return str(value)


# Market pays the seller back for its own discount and for Plus and Spasibo points spent by the buyer,
# so the seller sold at the price before them: buyer payment + these per-unit amounts x count.
COMPENSATED = ('shopMarketplaceDiscount', 'yandexPlusDiscount', 'spasiboDiscount')
SALES_NORMALIZER_VERSION = 'ym-realization-compensated-v1'


def compensated(raw, quantity):
    total = Decimal(0)
    for key in COMPENSATED:
        value = raw.get(key)
        if value in (None, ''): continue
        try:
            if isinstance(value, bool): raise ValueError()
            unit = Decimal(str(value))
            if not unit.is_finite() or unit < 0 or unit >= Decimal('1000000000'): raise ValueError()
        except (InvalidOperation, ValueError):
            raise ResponseError('invalid_yandex_money') from None
        total += unit * quantity
    return total.quantize(Decimal('.01'))


def sales_records(rows, since, until):
    from .marketplace_work import digest
    seen = {}
    for raw in rows:
        sheet = raw.get('_sheet')
        if sheet in ('report_available', 'report_unavailable'): continue
        if sheet not in ('delivered', 'returned'): raise ResponseError('invalid_yandex_sales_sheet')
        returned = sheet == 'returned'
        when = day(raw.get('returnWarehouseOrScAcceptDate') if returned else raw.get('deliveryDate'))
        if not since <= when <= until: continue
        sku = identity(raw.get('yourSku'))
        quantity = integer(raw.get('returnedCount') if returned else raw.get('deliveredCount'))
        total_key = 'returnPriceSumWithVatAndDiscounts' if returned else 'deliveredPriceSumWithVatAndDiscounts'
        amount = money(raw.get(total_key))
        if amount < 0: raise ResponseError('invalid_yandex_money')
        amount += compensated(raw, quantity)
        key = digest([identity(raw.get('_campaign_id')), identity(raw.get('orderId')), sku, sheet, str(when)])
        record = {'day': str(when), 'sku': sku, 'article': sku, 'name': str(raw.get('offerName') or ''),
                  'kind': 'return' if returned else 'sale', 'quantity': quantity, 'amount': amount}
        if key in seen:
            if seen[key][0] != record: raise ResponseError('conflicting_yandex_sales_rows')
            continue
        seen[key] = (record, raw)
    yield from ((key, record, raw) for key, (record, raw) in seen.items())


def prune(db, job, identities, *, scopes=None):
    """Replace only the verified scope, retaining IDs of unchanged evidence."""
    query = select(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == job.account_id,
                              Fact.kind == job.kind, Fact.day >= job.since, Fact.day <= job.until)
    for fact in db.scalars(query):
        if scopes is not None and (str(fact.raw.get('_campaign_id')), fact.day.strftime('%Y-%m')) not in scopes:
            continue
        if fact.source_id not in identities:
            db.delete(fact)
    db.flush()


def capture(db, job, account, rows):
    from .marketplace_work import save_fact, upsert_offer, digest, legacy
    if job.kind == 'sales':
        from .marketplace_normalization import lock_source
        lock_source(db, job.tenant_id)
    if job.kind == 'catalog':
        seen = set()
        for raw in rows:
            offer = raw.get('offer')
            if not isinstance(offer, dict): raise ResponseError('invalid_yandex_catalog')
            external = identity(offer.get('offerId'))
            if external in seen: raise ResponseError('duplicate_yandex_offer')
            seen.add(external)
            codes = offer.get('barcodes', [])
            if not isinstance(codes, list) or any(not isinstance(value, str) for value in codes): raise ResponseError('invalid_yandex_catalog')
            upsert_offer(db, account, external, external, str(offer.get('name') or ''), codes, authoritative=True)
        from .assortment import import_assortment
        job.result = {'cards': len(seen), 'assortment': import_assortment(db, job.tenant_id)}
    elif job.kind == 'orders':
        records = {}
        for raw in rows:
            if raw.get('fake') is True: continue
            order, campaign = identity(raw.get('orderId')), identity(raw.get('campaignId'))
            when = day(raw.get('creationDate'))
            if not job.since <= when <= job.until: continue
            status = raw.get('status')
            if not isinstance(status, str): raise ResponseError('invalid_yandex_order')
            if not isinstance(raw.get('items'), list): raise ResponseError('invalid_yandex_order')
            for item in raw['items']:
                # Market keeps lines removed from an order in its items with count 0 (seen 18.11.2026 on
                # DELIVERY orders); they are not ordered units, so skip them instead of failing the page.
                sku, count = identity(item.get('offerId')), integer(item.get('count'), zero=True)
                if count == 0: continue
                key = campaign+':'+order+':'+identity(item.get('id'))
                value = (sku, when, 'cancelled' if status == 'CANCELLED' else 'ordered', count, raw)
                if key in records and records[key] != value: raise ResponseError('conflicting_order_pages')
                records[key] = value
                upsert_offer(db, account, sku, sku, str(item.get('offerName') or ''))
        prune(db, job, records)
        for key, (sku, when, category, quantity, raw) in records.items():
            save_fact(db, job, key, sku, when, category, None, quantity, raw)
        job.result = {'order_lines': len(records), 'unit': 'marketplace_unit', 'cancelled_excluded_from_metrics': True}
    elif job.kind == 'stocks':
        db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'stocks'))
        db.flush()
        seen, unknown, inconsistent = set(), 0, 0
        for raw in rows:
            sku, warehouse = identity(raw.get('offerId')), identity(raw.get('_warehouse_id'))
            model = raw.get('_model')
            if model not in ('FBS', 'FBY'): raise ResponseError('invalid_yandex_stock')
            stocks = raw.get('stocks')
            if not isinstance(stocks, list): raise ResponseError('invalid_yandex_stock')
            upsert_offer(db, account, sku, sku)
            categories, amounts = set(), {}
            for stock in stocks:
                kind = stock.get('type')
                if not isinstance(kind, str) or not kind: raise ResponseError('invalid_yandex_stock')
                category = 'quantity' if kind == 'AVAILABLE' else 'ym_'+kind.lower()
                key = (sku, model, warehouse, category)
                if key in seen or category in categories: raise ResponseError('duplicate_stock_row')
                seen.add(key); categories.add(category)
                quantity = integer(stock.get('count'), zero=True)
                amounts[kind] = quantity
                save_fact(db, job, digest(key), sku, legacy.today(), category, None, quantity, raw, model+' · '+warehouse)
            # FIT is good stock INCLUDING reservations. FBS can omit AVAILABLE
            # while supplying both FIT and FREEZE: subtract the known reserve.
            # FIT alone does not establish the sellable quantity.
            if 'AVAILABLE' not in amounts and {'FIT', 'FREEZE'} <= amounts.keys():
                if amounts['FREEZE'] > amounts['FIT']:
                    inconsistent += 1; unknown += 1
                else:
                    key = (sku, model, warehouse, 'quantity')
                    save_fact(db, job, digest(key), sku, legacy.today(), 'quantity', None, amounts['FIT']-amounts['FREEZE'],
                              {**raw, '_availability_basis': 'fit_minus_freeze'}, model+' · '+warehouse)
            elif 'AVAILABLE' not in amounts: unknown += 1
            if 'AVAILABLE' not in amounts and (not {'FIT', 'FREEZE'} <= amounts.keys() or amounts['FREEZE'] > amounts['FIT']):
                save_fact(db, job, digest((sku, model, warehouse, 'availability_unknown')), sku, legacy.today(),
                          'availability_unknown', None, None, raw, model+' · '+warehouse)
        job.result = {'rows': len(rows), 'batch_attribution': 'unknown', 'availability_unknown_rows': unknown,
                      'reserve_exceeds_fit_rows': inconsistent}
    elif job.kind == 'prices':
        db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'prices'))
        db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'price_benchmarks'))
        db.flush()
        seen, missing, missing_offers = set(), 0, []
        recommendations = {}
        for item in rows:
            if item.get('_sheet') != 'price_recommendation': continue
            value = item.get('value')
            if not isinstance(value, dict) or not isinstance(value.get('offer'), dict): raise ResponseError('invalid_yandex_recommendation')
            external = identity(value['offer'].get('offerId'))
            if external in recommendations: raise ResponseError('duplicate_yandex_recommendation')
            recommendation = value.get('recommendation') or {}
            if not isinstance(recommendation, dict): raise ResponseError('invalid_yandex_recommendation')
            thresholds = recommendation.get('competitivenessThresholds') or {}
            if not isinstance(thresholds, dict): raise ResponseError('invalid_yandex_recommendation')
            for target in thresholds.values():
                if target is None: continue
                if not isinstance(target, dict) or target.get('currencyId') not in ('RUR','RUB') or money(target.get('value')) <= 0:
                    raise ResponseError('invalid_yandex_recommendation')
            recommendations[external] = value
            save_fact(db, job, external, external, legacy.today(), 'recommendation', None, None, value, kind='price_benchmarks')
        for raw in rows:
            if raw.get('_sheet') == 'price_recommendation': continue
            sku = identity(raw.get('offerId'))
            if sku in seen: raise ResponseError('duplicate_yandex_price')
            seen.add(sku)
            upsert_offer(db, account, sku, sku)
            price = raw.get('price', {})
            if not isinstance(price, dict): raise ResponseError('invalid_yandex_price')
            # Market returns price.updatedAt alone after a price was removed.
            # A complete snapshot removes the previous value, never writes 0.
            if price.get('value') is None:
                missing += 1
                missing_offers.append(sku)
                continue
            if price.get('currencyId') not in ('RUR', 'RUB'): raise ResponseError('unsupported_sales_currency')
            amount = money(price.get('value'))
            if amount < 0: raise ResponseError('invalid_yandex_money')
            upsert_offer(db, account, sku, sku)
            raw = {**raw, '_market_recommendation': recommendations.get(sku)}
            save_fact(db, job, sku, sku, legacy.today(), 'price', amount, None, raw)
        job.result = {'prices': len(seen)-missing, 'without_price': missing, 'without_price_offers': sorted(missing_offers),
                      'observed_offers': sorted(seen), 'recommendations':len(recommendations)}
    elif job.kind == 'sales':
        records = list(sales_records(rows, job.since, job.until))
        missing = [raw for raw in rows if raw.get('_sheet') == 'report_unavailable']
        inactive = [raw for raw in missing if campaign_inactive(db, job, raw)]
        missing = [raw for raw in missing if raw not in inactive]
        available = {(identity(raw.get('_campaign_id')), raw.get('_report_month')) for raw in rows if raw.get('_sheet') != 'report_unavailable'}
        # A missing report for one campaign/month never removes that scope's
        # previous facts, nor prevents publishing another verified campaign.
        for campaign, month in available:
            try: first = date.fromisoformat(month+'-01'); last = date(first.year+first.month//12, first.month%12+1, 1)
            except (TypeError, ValueError): raise ResponseError('invalid_yandex_report_month') from None
        prune(db, job, {key for key, _, _ in records}, scopes=available)
        for key, record, raw in records:
            sign = -1 if record['kind'] == 'return' else 1
            upsert_offer(db, account, record['sku'], record['article'], record['name'])
            save_fact(db, job, key, record['sku'], date.fromisoformat(record['day']), record['kind'],
                      record['amount']*sign, record['quantity']*sign, raw, normalizer_version=SALES_NORMALIZER_VERSION)
        job.result = {'operations': len(records), 'basis': 'realization_delivery_and_return_acceptance',
                      'available_reports': len(available), 'available_scopes': sorted([list(scope) for scope in available]),
                      'missing_reports': missing, **({'inactive_reports': inactive} if inactive else {}),
                      **({'coverage_scope': 'partial'} if missing else {})}
    elif job.kind == 'finance':
        if any(raw.get('_sheet') == 'report_unavailable' for raw in rows):
            job.result = {'operations': 0, 'coverage_scope': 'partial', 'missing_reports': rows, 'available_reports': 0}
            return
        occurrences, count = Counter(), 0
        identities = set()
        for raw in rows:
            when = day(raw.get('serviceDateTime') or raw.get('serviceDate'))
            if not job.since <= when <= job.until: continue
            cost = money(raw.get('totalAmount') if raw.get('_sheet') == 'placement' else raw.get('servicePrice'))
            external = identity(raw['shopSku']) if raw.get('shopSku') else ''
            fingerprint = digest(raw); occurrences[fingerprint] += 1
            key = fingerprint+':'+str(occurrences[fingerprint])
            identities.add(key)
            save_fact(db, job, key, external, when, SERVICE_GROUPS.get(raw.get('_sheet'), 'unclassified'), -cost, None, raw)
            count += 1
        prune(db, job, identities)
        job.result = {'operations': count, 'classification': 'required', 'basis': 'service_date'}
    elif job.kind in ('funnel', 'payments', 'ads', 'promos', 'reviews', 'questions'):
        from .yandex_analytics import capture as capture_analytics
        capture_analytics(db, job, account, rows)
    else: raise ResponseError('contract_not_verified')


def overview(db, user):
    from collections import defaultdict
    from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceJob as Job, MarketplaceStream as Stream
    from ..security import permissions
    from .marketplace_work import account_key, coverage
    tenant = user['tenant_id']
    account = db.scalar(select(Account).where(Account.tenant_id == tenant, Account.provider == 'ym', Account.account_key == account_key('ym')))
    if not account: return {'connected': False}
    streams = {s.kind:s for s in db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.account_id == account.id))}
    jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account.id, Job.status == 'done').order_by(Job.updated_at.desc())))
    latest = {}
    for job in jobs: latest.setdefault(job.kind, job)
    offers = list(db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.account_id == account.id)))
    facts = list(db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.account_id == account.id)))
    from datetime import timedelta
    from .marketplace_reports import today
    order_since, order_until = today()-timedelta(days=29), today()
    stocks, prices, ordered = {}, {}, defaultdict(int)
    models = defaultdict(lambda:{'orders':set(), 'ordered_units':0, 'cancelled_units':0, 'available':0})
    for fact in facts:
        if fact.kind == 'stocks' and fact.category == 'quantity':
            stocks[fact.external_sku] = stocks.get(fact.external_sku,0)+(fact.quantity or 0)
            models[fact.raw.get('_model','unknown')]['available'] += fact.quantity or 0
        elif fact.kind == 'prices': prices[fact.external_sku] = str(fact.amount)
        elif fact.kind == 'orders' and order_since <= fact.day <= order_until:
            model = fact.raw.get('programType','unknown')
            models[model]['orders'].add(fact.raw.get('orderId'))
            models[model]['cancelled_units' if fact.category == 'cancelled' else 'ordered_units'] += fact.quantity or 0
            if fact.category != 'cancelled': ordered[fact.external_sku] += fact.quantity or 0
    def period(kind):
        job=latest.get(kind)
        return {'since':str(job.since),'until':str(job.until)} if job else None
    def state(kind):
        stream=streams.get(kind)
        return {'updated_at':stream.last_success_at if stream else None,'enabled':bool(stream and stream.enabled),'error':stream.error if stream else None}
    sales=latest.get('sales')
    finance=latest.get('finance')
    stock_job=latest.get('stocks')
    campaigns=next((j.checkpoint.get('campaigns') for j in jobs if j.checkpoint.get('campaigns')),[])
    output={'connected':True,'business_id':account.account_key,'account_id':account.id,'shops':campaigns,
        'catalog':{**state('catalog'),'offers':len(offers),'mapped':sum(bool(o.sku_id) for o in offers)},
        'orders':{**state('orders'),'period':{'since':str(order_since),'until':str(order_until)} if 'orders' in latest else None,'orders':sum(len(m['orders']) for m in models.values()),
                  'ordered_units':sum(m['ordered_units'] for m in models.values()),'cancelled_units':sum(m['cancelled_units'] for m in models.values())},
        'stocks':{**state('stocks'),'available':sum(stocks.values()) if stock_job else None,
                  'unknown_rows':stock_job.result.get('availability_unknown_rows',0) if stock_job else None,
                  'reserve_conflicts':stock_job.result.get('reserve_exceeds_fit_rows',0) if stock_job else None},
        'prices':{**state('prices'),'priced':len(prices),'without_price':latest['prices'].result.get('without_price',0) if 'prices' in latest else None},
        'sales':{**state('sales'),'period':period('sales'),'complete':coverage([j for j in jobs if j.kind=='sales'],sales.since,sales.until) if sales else False,
                  'known_net_amount':str(sum((f.amount for f in facts if f.kind=='sales' and sales.since<=f.day<=sales.until),Decimal(0))) if sales and sales.result.get('available_reports') else None,
                  'missing_reports':sales.result.get('missing_reports',[]) if sales else []},
        'models':[{'model':key,**{k:len(v) if isinstance(v,set) else v for k,v in value.items()}} for key,value in sorted(models.items())],
        'products':[{'offer_id':o.external_sku,'name':o.name,'sku_id':o.sku_id,'available':stocks.get(o.external_sku),'price':prices.get(o.external_sku),
                     'ordered_units':ordered.get(o.external_sku,0),'unit_factor_confirmed':confirmed_factor(o) is not None}
                    for o in sorted(offers,key=lambda o:(-ordered.get(o.external_sku,0),o.name))]}
    if 'finance.read' in permissions(user):
        financial=[f for f in facts if f.kind=='finance' and (not finance or finance.since<=f.day<=finance.until)]
        groups=defaultdict(lambda:Decimal(0))
        for fact in financial:groups[fact.category]-=fact.amount
        output['finance']={**state('finance'),'period':period('finance'),'service_cost':str(sum(groups.values(),Decimal(0))) if finance else None,
                           'operations':len(financial),'groups':{key:str(value) for key,value in groups.items()},'settlement_verified':False}
    return output
