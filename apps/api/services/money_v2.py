"""Sales and finance read models for the new workspace.

Amounts come only from loaded marketplace operations. A part that no source
reports (WB logistics before its finance report covers the period, product
cost not entered) is
returned as unknown and listed in `gaps`, never as zero.
"""
from collections import defaultdict
from copy import deepcopy
import json
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import event, func, select, union_all
from sqlalchemy.orm import Session
from . import product_names
from ..models import SKU
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job
from .marketplace_work import coverage
from .offer_units import confirmed_factor


@event.listens_for(Session, "after_flush")
def invalidate_activity_evidence(db, _context):
    if any(isinstance(row, (Fact, Job)) for row in (*db.new, *db.dirty, *db.deleted)):
        for key in list(db.info):
            if isinstance(key, tuple) and key and key[0] == "active-since":
                del db.info[key]

ZERO = Decimal(0)
GROUPS = {
    'commission': 'Комиссия площадки', 'logistics': 'Логистика и доставка', 'storage': 'Хранение и размещение',
    'ads': 'Реклама и продвижение', 'acquiring': 'Эквайринг', 'services': 'Подписки и сервисы',
    'penalties': 'Штрафы', 'compensation': 'Компенсации', 'other': 'Прочее',
    'wb_estimate': 'Удержания WB из продаж (комиссия, логистика и хранение вместе)',
}
# Ozon accrual type ids (/v1/finance/accrual/types) grouped into report lines.
OZON_TYPES = {
    'commission': {69},
    'acquiring': {1},
    'logistics': {2, 6, 9, 12, 13, 16, 17, 21, 28, 29, 30, 32, 40, 42, 43, 44, 45, 53, 56, 58, 59, 64, 67, 71, 73, 77, 88, 97, 98, 99, 100,
                  101, 106, 107, 110, 111, 112, 113, 114, 115, 120, 121, 131, 132, 133, 134, 135},
    'storage': {46, 60, 78, 79, 102},
    'ads': {3, 4, 5, 19, 23, 31, 33, 36, 41, 47, 48, 49, 50, 54, 55, 61, 70, 74, 75, 80, 87, 96, 116, 119, 130},
    'services': {15, 24, 27, 34, 35, 37, 38, 39, 51, 52, 76, 82, 84, 85, 86, 95, 103, 105, 108, 109, 117, 118, 125, 126, 127, 128, 129},
    'penalties': {14, 89, 90, 91, 92, 93, 94},
    # /v1/finance/accrual/types, checked 2026-10-29:
    # 57 RealizationReportCorrection — signed correction of service costs.
    'compensation': {8, 10, 25, 57, 81, 104},
}
OZON_GROUP = {type_id: group for group, ids in OZON_TYPES.items() for type_id in ids}
PROVIDERS = {'wb': 'Wildberries', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}


def per_session(function=None, *, scope=None):
    """Reuse a read-only overview within one database session (one request):
    the brief and the sales-drop causes both need prices and stock. scope(user)
    says what in the user the result depends on — all permissions by default;
    the morning digest asks for every role in one request, and an overview
    that does not depend on them is computed once."""
    from functools import wraps
    def decorate(function):
        @wraps(function)
        def wrapper(db, user, *args, **kwargs):
            from ..security import permissions
            part = scope(user) if scope else frozenset(permissions(user))
            transaction = db.info.get('projection-request')
            if transaction is None:
                db.connection()
                transaction = db.get_transaction()
            params = json.dumps([args, kwargs], sort_keys=True, default=str)
            key = (function.__module__, function.__name__, transaction, user['tenant_id'], user['id'], part, params)
            if key not in db.info: db.info[key] = function(db, user, *args, **kwargs)
            # A shallow copy: callers may replace top-level keys (the prices endpoint filters items).
            return deepcopy(db.info[key])
        return wrapper
    return decorate(function) if function else decorate


def amount(value):
    if not isinstance(value, dict) or value.get('amount') in (None, ''): return ZERO
    return Decimal(str(value['amount']))


def previous(since, until):
    end = since-timedelta(days=1)
    return end-(until-since), end


def accounts_of(db, tenant):
    return {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant).order_by(Account.provider, Account.label))}


def has_accounting_activity(db, tenant, since, until):
    activity = select(Fact.id).join(Account, Account.id == Fact.account_id).where(
        Fact.tenant_id == tenant, Account.tenant_id == tenant,
        Fact.kind.in_(('finance', 'sales')), Fact.day.between(since, until),
    )
    return db.scalar(select(activity.exists()))


def active_since(db, tenant, account_id):
    """The account's first day of activity, when a loaded window before it proves there was none.

    A cabinet opened mid-month has nothing to load before its first order or
    settlement. Without a successful load covering earlier days (WB and Ozon
    history simply starts where loading started) nothing is assumed.
    """
    scope = db.info.get('projection-request')
    if scope is None:
        db.connection()
        scope = db.get_transaction()
    key = ('active-since', scope, tenant, account_id)
    if key in db.info:
        return db.info[key]
    result = _active_since(db, tenant, account_id)
    db.info[key] = result
    return result


def _active_since(db, tenant, account_id):
    kinds = ('orders', 'finance', 'sales')
    # An equality on kind lets PostgreSQL take the first day from the existing
    # (tenant, kind, day, account) index instead of scanning all fact kinds.
    first_days = union_all(*(select(func.min(Fact.day).label('day')).where(
        Fact.tenant_id == tenant, Fact.account_id == account_id, Fact.kind == kind) for kind in kinds)).subquery()
    first = db.scalar(select(func.min(first_days.c.day)))
    if first is None: return None
    proof = db.scalar(select(Job.id).where(Job.tenant_id == tenant, Job.account_id == account_id, Job.kind.in_(kinds),
                                           Job.status == 'done', Job.since < first).limit(1))
    return first if proof else None


def complete(db, tenant, account_id, kind, since, until):
    started = active_since(db, tenant, account_id)
    if started and started > since:
        if started > until: return True  # the account had not started yet
        since = started
    jobs = db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account_id, Job.kind == kind, Job.status == 'done',
                                        Job.since <= until, Job.until >= since))
    return coverage(list(jobs), since, until)


def complete_days(db, tenant, account_id, kind, since, until):
    """The same coverage rule as complete(), with account evidence loaded once."""
    started = active_since(db, tenant, account_id)
    jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account_id, Job.kind == kind,
        Job.status == 'done', Job.since <= until, Job.until >= since)))
    cursor, result = since, {}
    while cursor <= until:
        result[cursor] = bool(started and cursor < started) or coverage(jobs, cursor, cursor)
        cursor += timedelta(days=1)
    return result


def loaded_through(db, tenant, account_id, kind, since, until):
    """The last day up to which the period is covered without gaps, or None."""
    started = active_since(db, tenant, account_id)
    if started and started > since: since = min(started, until)
    jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account_id, Job.kind == kind, Job.status == 'done',
                                             Job.since <= until, Job.until >= since)))
    ends = sorted({min(job.until, until) for job in jobs if job.until >= since}, reverse=True)
    return next((end for end in ends if coverage(jobs, since, end)), None)


def catalog(db, tenant):
    """Offer → product link and product fields used by both reports."""
    offers = {(o.account_id, o.external_sku): o for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant))}
    ids = {o.sku_id for o in offers.values() if o.sku_id}
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_(ids)))} if ids else {}
    from ..workspace_v2_models import WorkspaceProductDetail
    photos = {d.sku_id: d.photo_url for d in db.scalars(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id == tenant, WorkspaceProductDetail.sku_id.in_(ids)))} if ids else {}
    return offers, skus, photos


def row_key(offers, skus, account, external):
    offer = offers.get((account.id, external))
    if offer and offer.sku_id in skus: return offer.sku_id
    return 'offer:'+account.id+':'+external


def row_head(key, offers, skus, photos, account=None, external=''):
    if key in skus:
        s = skus[key]
        return {'id': s.id, 'code': s.code, 'name': s.name, 'photo_url': photos.get(s.id), 'linked': True}
    offer = offers.get((account.id, external)) if account else None
    name = (offer.name or offer.article) if offer else ''
    return {'id': None, 'code': (offer.article if offer else '') or external, 'name': product_names.display(None, name, f'Товар {external}'),
            'photo_url': None, 'linked': False, 'provider': account.provider if account else None}


def sales(db, user, since, until, provider='all', *, include_daily=False, by_offer=False):
    tenant = user['tenant_id']
    prev_since, prev_until = previous(since, until)
    accounts = accounts_of(db, tenant)
    if provider != 'all': accounts = {k: a for k, a in accounts.items() if a.provider == provider}
    offers, skus, photos = catalog(db, tenant)
    rows = db.execute(select(Fact.account_id, Fact.external_sku, Fact.day, Fact.category, func.sum(Fact.amount), func.sum(Fact.quantity), func.max(Fact.updated_at))
                      .where(Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.day >= prev_since, Fact.day <= until)
                      .group_by(Fact.account_id, Fact.external_sku, Fact.day, Fact.category)).all()
    empty = lambda: {'revenue': ZERO, 'returns_amount': ZERO, 'units': 0, 'returns': 0}
    totals = {(a, p): empty() for a in accounts for p in ('current', 'previous')}
    daily = defaultdict(lambda: defaultdict(lambda: ZERO))
    products, updated = {}, None
    fact_rows = defaultdict(lambda: {'revenue_operational': ZERO, 'units': 0, 'returns': 0, 'returns_amount': ZERO, 'orders_units': 0})
    for account_id, external, day, category, total, quantity, changed in rows:
        account = accounts.get(account_id)
        if not account: continue
        part = 'current' if day >= since else 'previous'
        value, units, is_return = abs(total or ZERO), abs(quantity or 0), category == 'return'
        bucket = totals[(account_id, part)]
        if is_return: bucket['returns_amount'] += value; bucket['returns'] += units
        else: bucket['revenue'] += value; bucket['units'] += units
        net = -value if is_return else value
        key = row_key(offers, skus, account, external)
        if key not in products:
            products[key] = {**row_head(key, offers, skus, photos, account, external), 'revenue': ZERO, 'previous_revenue': ZERO, 'units': 0, 'returns': 0, 'channels': {}}
        item = products[key]
        if part == 'previous':
            item['previous_revenue'] += net
            continue
        if include_daily and by_offer:
            detail = fact_rows[day, account_id, external]
            detail['revenue_operational'] += net
            detail['returns' if is_return else 'units'] += units
            if is_return: detail['returns_amount'] += value
        daily[str(day)][account.provider] += net
        if is_return: item['returns'] += units
        else: item['units'] += units
        item['revenue'] += net
        channel = item['channels'].setdefault(account.provider, {'revenue': ZERO, 'units': 0})
        channel['revenue'] += net; channel['units'] += 0 if is_return else units
        updated = max(updated, changed) if updated else changed

    def view(bucket):
        net = bucket['revenue']-bucket['returns_amount']
        return {'revenue': str(bucket['revenue']), 'returns_amount': str(bucket['returns_amount']), 'net': str(net),
                'units': bucket['units'], 'returns': bucket['returns'],
                'average': str((bucket['revenue']/bucket['units']).quantize(Decimal('.01'))) if bucket['units'] else None}
    providers, sums = [], {p: empty() for p in ('current', 'previous')}
    for account in accounts.values():
        ok = complete(db, tenant, account.id, 'sales', since, until)
        ok_prev = complete(db, tenant, account.id, 'sales', prev_since, prev_until)
        for part in sums:
            for k, v in totals[(account.id, part)].items(): sums[part][k] += v
        providers.append({'provider': account.provider, 'label': account.label, 'name': PROVIDERS.get(account.provider, account.provider),
                          'complete': ok, 'previous_complete': ok_prev,
                          'current': view(totals[(account.id, 'current')]), 'previous': view(totals[(account.id, 'previous')])})
    jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id.in_(list(accounts)), Job.kind == 'sales', Job.status == 'done', Job.since <= until, Job.until >= since)))
    days, cursor = [], since
    while cursor <= until:
        values = daily.get(str(cursor), {})
        provider_values = {}
        for key in {a.provider for a in accounts.values()}:
            known = all(coverage([j for j in jobs if j.account_id == a.id], cursor, cursor) for a in accounts.values() if a.provider == key)
            provider_values[key] = str(values.get(key, ZERO)) if known or key in values else None
        days.append({'day': str(cursor), **provider_values})
        cursor += timedelta(days=1)
    items = [p for p in products.values() if p['revenue'] or p['units'] or p['returns']]
    for p in products.values():
        p['revenue'], p['previous_revenue'] = str(p['revenue']), str(p['previous_revenue'])
        for c in p['channels'].values(): c['revenue'] = str(c['revenue'])
    items.sort(key=lambda p: -Decimal(p['revenue']))
    result = {'since': str(since), 'until': str(until),
            'revenue_basis': {'key': 'operational_sales_net_returns', 'label': 'Выручка по продажам',
                              'description': 'Оперативные продажи минус возвраты по дате продажи площадки; календарные дни МСК, включая выбранный последний день.',
                              'timezone': 'Europe/Moscow'},
            'units_basis': 'sold_marketplace_units_before_returns',
            'previous': {'since': str(prev_since), 'until': str(prev_until)},
            'complete': bool(providers) and all(p['complete'] for p in providers), 'previous_complete': bool(providers) and all(p['previous_complete'] for p in providers),
            'total': {'current': view(sums['current']), 'previous': view(sums['previous'])},
            'providers': providers, 'daily': days, 'products': items, 'updated_at': updated}
    if include_daily and by_offer:
        # Count normalized orders once at account/day grain. An Ozon posting
        # with several products must never turn into several orders. Units
        # retain the established today_metrics.orders basis (cancelled excluded).
        from .today_metrics import orders as order_metrics
        order_jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.kind == 'orders', Job.status == 'done',
            Job.since <= until, Job.until >= since-timedelta(days=30))))
        identities, unrecognized = defaultdict(set), set()
        for account_id, external, day, quantity, raw in db.execute(select(Fact.account_id, Fact.external_sku, Fact.day, Fact.quantity, Fact.raw).where(
                Fact.tenant_id == tenant, Fact.kind == 'orders', Fact.category == 'ordered', Fact.day >= since, Fact.day <= until)):
            if account_id not in accounts: continue
            fact_rows[day,account_id,external]['orders_units'] += quantity or 0
            account = accounts[account_id]
            identity = raw.get('srid') if account.provider == 'wb' else (str(raw.get('_schema'))+':'+str(raw['posting_number']) if raw.get('posting_number') else None)
            if identity: identities[day,account_id].add(identity)
            else: unrecognized.add((day,account_id))
        result['order_daily'] = []
        for account_id, account in accounts.items():
            measured = order_metrics(db,tenant,{account_id:account},order_jobs,since,until)
            for entry in measured['daily']:
                key = (date.fromisoformat(entry['day']),account_id)
                known = entry['value'] is not None
                result['order_daily'].append(dict(day=key[0],account_id=account_id,orders=len(identities[key]),
                    units_complete=known,complete=known and key not in unrecognized))
        result['fact_rows'] = [dict(day=day, account_id=account_id, external_sku=external, **values)
                               for (day, account_id, external), values in fact_rows.items()]
    return result


def ozon_operations(raw):
    """Split one Ozon accrual into (sku, group, amount) parts plus revenue.

    Parts that the payload does not explain are booked as `other`, so the
    parts always add up to the operation's total_amount.
    """
    total = amount(raw.get('total_amount'))
    parts, sales = [], []
    for product in (raw.get('posting') or {}).get('products') or []:
        sku = str(product.get('sku') or '')
        commission = product.get('commission') or {}
        quantity = product.get('quantity') or 0
        if commission:
            revenue = amount(commission.get('sale_amount')) or amount(commission.get('seller_price'))*quantity
            sales.append((sku, revenue, -abs(quantity) if revenue < 0 else abs(quantity)))
            parts.append((sku, 'revenue', revenue))
            parts.append((sku, 'commission', amount(commission.get('sale_commission') or commission.get('commission'))))
        for service in (product.get('delivery') or {}).get('services') or []:
            parts.append((sku, OZON_GROUP.get(service.get('type_id'), 'other'), amount(service.get('accrued'))))
    for item in (raw.get('item_fees') or {}).get('fees') or []:
        sku = str(item.get('sku') or '')
        for fee in item.get('fees') or []:
            parts.append((sku, OZON_GROUP.get(fee.get('type_id'), 'other'), amount(fee.get('accrued'))))
    fee = raw.get('non_item_fee')
    if fee: parts.append(('', OZON_GROUP.get(fee.get('type_id'), 'other'), amount(fee.get('accrued'))))
    rest = total-sum(v for _, _, v in parts)
    if rest:
        skus = {s for s, _, _ in parts if s}
        parts.append((skus.pop() if len(skus) == 1 else '', 'other', rest))
    return total, parts, sales


def wb_operations(raw):
    """The shared WB interpretation, adapted to the established group names."""
    from .wb_finance_math import split
    row = split(raw)
    sku, groups = row['external_sku'], defaultdict(lambda: ZERO)
    for key, value in row['components'].items():
        # Acquiring is a separate expense: a planned commission must not
        # replace it and then charge payment processing a second time.
        group = {'acceptance': 'storage', 'loyalty': 'other'}.get(key, key)
        groups[group] += value
    parts = [(sku, 'revenue', row['revenue'])] if row['sales'] or row['returns'] else []
    parts += [(sku, key, value) for key, value in groups.items() if value]
    sales = [(sku, row['revenue'], row['sales']-row['returns'])] if row['sales'] or row['returns'] else []
    return row['payout'], parts, sales


def finance(db, user, since, until, *, include_daily=False, provider='all', by_offer=False, revenue_evidence=None):
    tenant = user['tenant_id']
    accounts = accounts_of(db, tenant)
    if provider != 'all': accounts = {k: a for k, a in accounts.items() if a.provider == provider}
    offers, skus, photos = catalog(db, tenant)
    providers, products = [], {}
    from .product_cost_history import DatedCosts
    dated = DatedCosts(db, tenant, skus.keys())
    cost_flow = defaultdict(lambda: {'value': ZERO, 'complete': True})
    timeline = defaultdict(lambda: {'revenue': ZERO, 'payout': ZERO, 'cogs': ZERO, 'cost_complete': True})
    daily_products = defaultdict(lambda: {'payout': ZERO, 'revenue': ZERO, 'cogs': ZERO, 'complete': True,
                                         'expense_groups': defaultdict(lambda: ZERO)})
    fact_identity = {}
    provider_units = defaultdict(int)
    provider_offer_units = defaultdict(int)
    unknown_units = set()

    def product_identity(account, external):
        offer = offers.get((account.id, external))
        return offer.id if by_offer and offer else row_key(offers, skus, account, external)

    def record(day, account, external, revenue=ZERO, payout=ZERO, units=0, group=None, expense=ZERO):
        if include_daily:
            row = timeline[day]
            key = (day, product_identity(account, external) if external else 'shared:'+account.id)
            part = daily_products[key]
            part['payout'] += payout
            part['revenue'] += revenue
            if group: part['expense_groups'][group] -= expense
            fact_identity[key] = (account.id, external)
            row['revenue'] += revenue
            row['payout'] += payout
        if units:
            offer = offers.get((account.id, external))
            sku = skus.get(offer.sku_id) if offer else None
            factor = confirmed_factor(offer)
            provider_offer_units[account.id] += units
            item = product(account, external)
            item['offer_units'] += units
            if factor is None:
                unknown_units.add(product_identity(account, external))
                provider_units[account.id] = item['units'] = None
            else:
                converted = units*factor
                if provider_units[account.id] is not None: provider_units[account.id] += converted
                if item['units'] is not None: item['units'] += converted
            cost = dated.value(sku, day, returned=units < 0) if factor is not None else None
            flow = cost_flow[product_identity(account, external)]
            if cost is None:
                if include_daily:
                    part['complete'] = False
                    row['cost_complete'] = False
                flow['complete'] = False
                if units < 0 and sku is not None and dated.rows.get(sku.id): flow['return_basis'] = True
            else:
                cogs = cost*units*factor
                if include_daily:
                    part['cogs'] += cogs
                    row['cogs'] += cogs
                flow['value'] += cogs


    def product(account, external):
        key = product_identity(account, external) if external else 'shared:'+account.id
        if key not in products:
            head = row_head(row_key(offers, skus, account, external), offers, skus, photos, account, external) if external else {'id': None, 'code': '', 'name': 'Общие расходы '+PROVIDERS.get(account.provider, account.provider), 'photo_url': None, 'linked': False, 'shared': True}
            if by_offer:
                offer = offers.get((account.id, external))
                head.update(offer_id=offer.id if offer else None, account_id=account.id, external_sku=external)
            products[key] = {**head, 'units': 0, 'offer_units': 0, 'revenue': ZERO, 'fees': ZERO, 'payout': ZERO, 'fees_complete': True, 'providers': set(),
                             'expense_groups': defaultdict(lambda: ZERO)}
        products[key]['providers'].add(account.provider)
        return products[key]

    for account in accounts.values():
        lines, revenue, payout, unknown = defaultdict(lambda: ZERO), ZERO, ZERO, []
        # WB switches to its finance report only when it covers the whole
        # period; a partly loaded report would understate the withholdings.
        wb_report = account.provider == 'wb' and complete(db, tenant, account.id, 'finance', since, until)
        if account.provider == 'ym':
            kind, source = 'sales', 'отчёт реализации Яндекс Маркета; услуги загружены отдельно'
            unknown = list(GROUPS)
            unknown.remove('wb_estimate')
            for day, external, category, value, quantity in db.execute(select(Fact.day, Fact.external_sku, Fact.category, Fact.amount, Fact.quantity).where(
                    Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == 'sales', Fact.day >= since, Fact.day <= until)):
                item = product(account, external)
                item['revenue'] += value or ZERO
                item['fees_complete'] = False
                revenue += value or ZERO
                record(day, account, external, revenue=value or ZERO, units=quantity or 0)
            from .yandex_market import SERVICE_GROUPS
            unclassified_services = False
            for day, external, category, value, raw in db.execute(select(Fact.day, Fact.external_sku, Fact.category, Fact.amount, Fact.raw).where(
                    Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == 'finance', Fact.day >= since, Fact.day <= until)):
                # Interpret previously loaded rows without rewriting marketplace evidence.
                if category == 'unclassified': category = SERVICE_GROUPS.get(raw.get('_sheet'), category)
                group = category if category in GROUPS else 'other'
                unclassified_services |= group == 'other'
                lines[group] += value or ZERO
                item = product(account, external)
                item['fees'] += value or ZERO
                item['expense_groups'][group] -= value or ZERO
                record(day, account, external, group=group, expense=value or ZERO)
            if complete(db, tenant, account.id, 'finance', since, until):
                unknown = ['other'] if unclassified_services else []
            # The service report is available for inspection. It is not the
            # complete settlement ledger: never infer payout or profit from it.
        elif account.provider == 'ozon' or wb_report:
            kind, source = 'finance', 'начисления по операциям' if account.provider == 'ozon' else 'финансовый отчёт WB'
            operations = ozon_operations if account.provider == 'ozon' else wb_operations
            # P&L reconciles gross sales/returns against this same interpretation.
            # Carry only its evidence, avoiding a second fetch/decode/split of raw JSON.
            columns = [Fact.day, Fact.raw]
            if revenue_evidence is not None:
                columns += [Fact.id, Fact.payload_hash, Fact.revision]
                revenue_evidence[account.id] = []
            for fact in db.execute(select(*columns).where(Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == 'finance', Fact.day >= since, Fact.day <= until)):
                day, raw = fact[:2]
                total, parts, sold = operations(raw)
                if revenue_evidence is not None:
                    revenue_evidence[account.id].append((*fact[2:], [value for _, group, value in parts if group == 'revenue']))
                payout += total
                for sku, _, units in sold:
                    record(day, account, sku, units=units)
                for sku, group, value in parts:
                    item = product(account, sku)
                    item['payout'] += value
                    record(day, account, sku, revenue=value if group == 'revenue' else ZERO, payout=value,
                           group=group if group != 'revenue' else None, expense=value)
                    if group == 'revenue': revenue += value; item['revenue'] += value
                    else:
                        lines[group] += value; item['fees'] += value
                        item['expense_groups'][group] -= value
        else:
            kind, source = 'sales', 'продажи, сумма к перечислению'
            unknown = ['logistics', 'storage', 'ads', 'penalties']
            for day, external, category, value, quantity, raw in db.execute(select(Fact.day, Fact.external_sku, Fact.category, Fact.amount, Fact.quantity, Fact.raw).where(
                    Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == 'sales', Fact.day >= since, Fact.day <= until)):
                sign = -1 if category == 'return' else 1
                gross, paid = sign*abs(value or ZERO), sign*abs(Decimal(str(raw.get('forPay') or 0)))
                item = product(account, external)
                item['revenue'] += gross; item['payout'] += paid
                item['fees'] += paid-gross; item['fees_complete'] = False
                revenue += gross; payout += paid; lines['wb_estimate'] += paid-gross
                record(day, account, external, revenue=gross, payout=paid, units=sign*abs(quantity or 0), group='wb_estimate', expense=paid-gross)
            # Ad spend from the ads stream, once it has loaded: an expense of the product.
            if db.scalar(select(Job.id).where(Job.tenant_id == tenant, Job.account_id == account.id, Job.kind == 'ads', Job.status == 'done').limit(1)):
                unknown.remove('ads'); source = 'продажи (к перечислению) и расход на рекламу'
                for day, external, spend in db.execute(select(Fact.day, Fact.external_sku, Fact.amount).where(
                        Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == 'ads', Fact.day >= since, Fact.day <= until)):
                    spend = abs(spend or ZERO)
                    if not spend: continue
                    item = product(account, external)
                    item['payout'] -= spend; item['fees'] -= spend
                    payout -= spend; lines['ads'] -= spend
                    record(day, account, external, payout=-spend, group='ads', expense=-spend)
        ok = complete(db, tenant, account.id, kind, since, until)
        providers.append({'provider': account.provider, 'account_id': account.id, 'label': account.label, 'name': PROVIDERS.get(account.provider, account.provider),
                          'source': source, 'complete': ok, 'estimate': kind == 'sales', 'payout_known': account.provider != 'ym', 'units': provider_units[account.id],
                          'offer_units': provider_offer_units[account.id], 'units_basis': 'internal_product_units', 'offer_units_basis': 'marketplace_offer_units_net_returns',
                          'unit_basis_known': provider_units[account.id] is not None, 'revenue': str(revenue), 'payout': str(payout), 'fees': str(payout-revenue) if account.provider != 'ym' else str(sum(lines.values(), ZERO)),
                          'lines': [{'key': k, 'label': GROUPS[k], 'amount': str(lines[k])} for k in GROUPS if lines.get(k)],
                          'unknown': [{'key': k, 'label': GROUPS[k]} for k in unknown]})

    cost_missing, return_basis, unit_missing, cogs, covered_revenue, revenue_total = [], [], [], ZERO, ZERO, ZERO
    items = []
    for identity, item in products.items():
        sku = skus.get(item['id']) if item['id'] else None
        units = item['units']
        cost = sku.cost if sku and sku.cost and sku.cost > 0 else None
        item['cost'] = str(cost) if cost is not None else None
        item['version'] = sku.version if sku else None
        revenue_total += item['revenue']
        if item.get('shared'): item['cogs'] = None
        elif identity in unknown_units:
            item['cogs'] = None
            unit_missing.append(sku.id if sku else item['code'])
        elif sku and dated.rows.get(sku.id):
            flow = cost_flow[identity]
            item['cogs'] = flow['value'] if flow['complete'] else None
            item['cost'] = str((flow['value']/units).quantize(Decimal('.000001'))) if flow['complete'] and units else None
            if item['cogs'] is not None:
                cogs += item['cogs']; covered_revenue += item['revenue']
            elif flow.get('return_basis'): return_basis.append(sku.id)
            else: cost_missing.append(sku.id)
            item['cost_basis'] = 'dated_costs_return_basis_required'
        elif cost is not None:
            item['cogs'] = cost*units; cogs += item['cogs']; covered_revenue += item['revenue']
        else:
            item['cogs'] = None
            if item['revenue'] != 0 or units: cost_missing.append(sku.id if sku else item['code'] or 'unmapped')
        item['payout_known'] = 'ym' not in item['providers']
        item['unit_basis_known'] = identity not in unknown_units
        item['units_basis'] = 'internal_product_units'
        item['offer_units_basis'] = 'marketplace_offer_units_net_returns'
        item['profit'] = (item['payout'] if item.get('shared') else item['payout']-item['cogs'] if item['cogs'] is not None else None) if item['payout_known'] else None
        item['margin'] = str((item['profit']*100/item['revenue']).quantize(Decimal('.1'))) if item['profit'] is not None and item['revenue'] > 0 else None
        for k in ('revenue', 'fees', 'payout', 'cogs', 'profit'):
            item[k] = str(item[k]) if item[k] is not None else None
        item['providers'] = sorted(item['providers'])
        item['expense_groups'] = {key: str(value) for key, value in item['expense_groups'].items()}
        if item['revenue'] != '0' or item['payout'] != '0': items.append(item)
    items.sort(key=lambda p: (bool(p.get('shared')), -Decimal(p['revenue'])))
    payout = sum((Decimal(p['payout']) for p in providers), ZERO)
    revenue = sum((Decimal(p['revenue']) for p in providers), ZERO)
    coverage_share = (covered_revenue*100/revenue_total).quantize(Decimal('1')) if revenue_total > 0 else None
    gaps = []
    if unit_missing:
        gaps.append({'key': 'packaging', 'title': f'Единицы упаковки не подтверждены у {len(unit_missing)} товаров',
                     'description': 'Себестоимость продаж не рассчитана без подтверждённого коэффициента упаковки.',
                     'href': '/tools/marketplace-offers', 'count': len(unit_missing)})
    if cost_missing:
        gaps.append({'key': 'cost', 'title': f'Себестоимость не указана у {len(cost_missing)} товаров',
                     'description': 'Без неё прибыль считается только по товарам с себестоимостью. Укажите закупочную цену за единицу в таблице ниже.', 'count': len(cost_missing)})
    estimated = sorted(i for i in dated.return_estimated if i in {p['id'] for p in items if p.get('id')})
    notes = [{'key': 'cost_returns_estimated', 'title': f'Возвраты оценены по себестоимости на дату возврата у {len(estimated)} товаров',
              'description': 'Себестоимость этих товаров менялась, а площадка не сообщает дату исходной продажи возврата. По решению владельца 17.11.2026 такие возвраты оцениваются по цене, действующей на дату возврата.',
              'count': len(estimated), 'sku_ids': estimated, 'href': '/finance/calculations/costs'}] if estimated else []
    if return_basis:
        gaps.append({'key': 'cost_returns', 'title': f'Возвраты без цены закупки у {len(return_basis)} товаров',
                     'description': 'Себестоимость указана, но менялась, а площадка не сообщает дату исходной продажи возврата. Прибыль по этим товарам не посчитана, чтобы не угадывать цену. Проверьте даты версий себестоимости в расчётах.', 'count': len(return_basis),
                     'href': '/finance/calculations/costs', 'action': 'Открыть расчёты'})
    for p in providers:
        if p['unknown'] and p['provider'] == 'wb' and (through := max((loaded_through(db, tenant, a.id, 'finance', since, until) for a in accounts.values() if a.provider == 'wb'), default=None, key=lambda d: d or since)):
            gaps.append({'key': 'access:wb', 'title': f'Wildberries: финансовый отчёт загружен по {through:%d.%m.%Y}',
                         'description': f'WB присылает отчёт с задержкой, поэтому за период по {until:%d.%m.%Y} он неполный. Пока по WB учтены совокупные удержания из продаж'+(' и реклама' if 'реклам' in p['source'] else '')+'; отдельная разбивка: '+', '.join(u['label'].lower() for u in p['unknown'])+f' не загружена. Чтобы увидеть полный расчёт, выберите период до {through:%d.%m.%Y}.',
                         'href': f'/finance?period=custom&from={since.isoformat()}&to={through.isoformat()}', 'action': f'Показать по {through:%d.%m}'})
        elif p['provider'] == 'ym':
            gaps.append({'key': 'access:ym', 'title': 'Яндекс Маркет: выплаты и прибыль требуют сверки',
                         'description': 'Выручка берётся из отчёта реализации. Отчёт услуг сохранён отдельно и не подтверждает банковские выплаты. Сумма к выплате и прибыль по Яндексу не рассчитаны.', 'href': '/tools/marketplace-sources'})
        elif p['unknown']:
            loading = p['provider'] == 'wb' and any(a.provider == 'wb' and db.scalar(select(Job.id).where(Job.tenant_id == tenant, Job.account_id == a.id, Job.kind == 'finance', Job.status != 'failed').limit(1)) for a in accounts.values())
            gaps.append({'key': 'access:'+p['provider'], 'title': f'{p["name"]}: '+('финансовый отчёт за период ещё загружается' if loading else 'нет финансового отчёта'),
                         'description': ', '.join(u['label'] for u in p['unknown']).capitalize()+(' появятся отдельно, когда финансовый отчёт WB загрузится за весь период.' if loading else ' не загружены отдельно: проверьте историю и доступ ключа к категории «Финансы».')+' Пока учтены совокупные удержания из продаж'+(' и реклама.' if 'реклам' in p['source'] else '.'), 'href': '/settings/integrations'})
        if not p['complete']:
            gaps.append({'key': 'period:'+p['provider'], 'title': f'{p["name"]}: данные за период загружены не полностью',
                         'description': 'Часть дней ещё не загружена — суммы могут быть меньше фактических.', 'href': '/settings/integrations'})
    from .opex import money as opex_money
    for gap in gaps:
        if gap['key'] == 'access:wb':
            gap['import_href'] = '/finance/wb'
            gap['description'] += ' Если API не возвращает историю, загрузите недельные отчёты из кабинета в разделе «Финансы WB»; их можно сверить там отдельно.'
    from .business_accrual import projection
    expenses = projection(db, tenant, since, until)['summary']
    opex_count, opex_amount = expenses['count'], Decimal(expenses['opex'])
    profit = payout-cogs if not cost_missing and not unit_missing and not return_basis and all(p.get('payout_known', True) for p in providers) else None
    marketplace_ads = -sum((Decimal(line['amount']) for p in providers for line in p['lines'] if line['key'] == 'ads'), ZERO)
    ads_adjustment = marketplace_ads if expenses['ads_source'] == 'bank' and provider == 'all' else ZERO
    if provider != 'all':
        # Company expenses are not a marketplace allocation.
        opex_count, opex_amount = 0, ZERO
    adjusted_profit = profit+ads_adjustment if profit is not None else None
    profit_known = sum((Decimal(p['profit']) for p in items if p['profit'] is not None), ZERO)
    after_opex = adjusted_profit-opex_amount if adjusted_profit is not None and opex_count and expenses['compatible_window'] else None
    after_opex_known = profit_known+ads_adjustment-opex_amount if opex_count and expenses['compatible_window'] and any(p['cogs'] is not None for p in items) else None
    if expenses['ads_source'] == 'unresolved':
        gaps.append({'key': 'ads_source', 'title': 'Источник рекламы не выбран',
                     'description': 'Выберите удержания площадок или выписку. До решения владельца банковская реклама исключена из прибыли, результат предварительный.',
                     'action': 'Выбрать источник рекламы'})
    unresolved = expenses['unresolved_out']
    if unresolved['count']:
        gaps.append({'key': 'unclassified', 'title': f'Не разнесено {unresolved["count"]} платежей на {unresolved["amount"]} ₽ — расходы могут быть занижены',
                     'description': 'Исходящие операции на проверке и без статьи не включены в прибыль. Суммы не дублируются, если строка имеет оба признака.',
                     'count': unresolved['count'], 'href': f'/finance/expenses?tab=review&from={since}&to={until}', 'action': 'На проверке'})
    result = {'since': str(since), 'until': str(until), 'providers': providers,
            'revenue_basis': {'key': 'marketplace_accruals_net_returns', 'label': 'Выручка по начислениям',
                              'description': 'Продажи минус возвраты по дате финансовой операции площадки. Без полного отчёта WB используется оценка из продаж; источник указан у каждой площадки.',
                              'timezone': 'Europe/Moscow'},
            'total': {'revenue': str(revenue), 'fees': str(sum((Decimal(p['fees']) for p in providers), ZERO)), 'payout': str(payout), 'cogs': str(cogs),
                      'payout_known': all(p.get('payout_known', True) for p in providers),
                      'cost_coverage': str(coverage_share) if coverage_share is not None else None,
                      'cost_missing_revenue_share': str(((revenue_total-covered_revenue)*100/revenue_total).quantize(Decimal('.1'))) if revenue_total > 0 else None,
                      'profit': str(profit) if profit is not None else None,
                      'opex': opex_money(opex_amount) if opex_count else None, 'opex_count': opex_count,
                      'financial_expenses': expenses['financial_expense'], 'bank_ads': expenses['bank_ads'],
                      'ads_source': expenses['ads_source'],
                      'marketplace_ads': opex_money(marketplace_ads), 'ads_adjustment': opex_money(ads_adjustment),
                      'accrual_compatible_window': expenses['compatible_window'],
                      'opex_accrual_since': expenses['accrual_since'], 'opex_accrual_until': expenses['accrual_until'],
                      'profit_after_opex': opex_money(after_opex) if after_opex is not None else None,
                      'profit_after_opex_known': opex_money(after_opex_known) if after_opex_known is not None else None,
                      'opex_prorated': expenses['opex_prorated'],
                      'unclassified_out': expenses['unclassified_out'], 'review_count': expenses['review_count'],
                      'unresolved_out': unresolved, 'cost_missing_count': len(cost_missing)+len(return_basis)+len(unit_missing),
                      'profit_after_financing': opex_money(after_opex-Decimal(expenses['financial_expense'])) if after_opex is not None else None,
                      'profit_known': str(profit_known),
                      'complete': not gaps},
            'groups': [{'key': k, 'label': v} for k, v in GROUPS.items()], 'products': items, 'gaps': gaps, 'notes': notes}

    if include_daily:
        if by_offer:
            result['fact_rows'] = [dict(day=day, account_id=fact_identity[day, identity][0],
                external_sku=fact_identity[day, identity][1], revenue=part['revenue'], cogs=part['cogs'],
                cost_complete=part['complete'], profit_known=part['payout']-part['cogs'] if part['complete'] else ZERO,
                expense_groups=dict(part['expense_groups'])) for (day, identity), part in daily_products.items()]
        jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.status == 'done',
                   Job.since <= until, Job.until >= since, Job.kind.in_(('sales', 'finance')))))
        result['daily'] = []
        cursor = since
        while cursor <= until:
            row = timeline[cursor]
            ok = bool(accounts) and row['cost_complete'] and all(
                p.get('payout_known', True) and not p['unknown'] and coverage([j for j in jobs if j.account_id == a.id and j.kind == ('finance' if p['source'] in ('начисления по операциям', 'финансовый отчёт WB') else 'sales')], cursor, cursor)
                for a, p in zip(accounts.values(), providers))
            profit = row['payout']-row['cogs'] if ok else None
            result['daily'].append({'day': str(cursor), 'revenue': str(row['revenue']),
                'profit': str(profit) if profit is not None else None, 'complete': ok,
                'profit_known': str(sum((p['payout']-p['cogs'] for (day, _), p in daily_products.items() if day == cursor and p['complete']), ZERO)),
                'margin': str((profit*100/row['revenue']).quantize(Decimal('.1'))) if profit is not None and row['revenue'] > 0 else None})
            cursor += timedelta(days=1)
    return result
