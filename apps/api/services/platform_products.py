"""SKU registry and product screen composed from fact and catalog services."""
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import and_, func, select
from ..models import SKU
from ..workspace_v2_models import WorkspaceProductDetail
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as MPFact
from ..report_schemas import ReportPeriod
from ..security import permissions
from . import customization, platform_core as core, reports_v3, workspace_v2, content_v2, product_log_v2, tasks_v2
from .assortment import DEMO_CODES
from .offer_units import confirmed_factor
from .product_cost_history import DatedCosts


def catalog(db, user, status='active', identity=None):
    query = select(SKU).where(SKU.tenant_id == user['tenant_id'])
    if status == 'component':
        query = query.where(SKU.is_component.is_(True))
    elif status == 'off':
        query = query.where(SKU.status.in_(('paused', 'archived')))
    elif status:
        query = query.where(SKU.status == status)
    if not identity and status != 'component':
        query = query.where(SKU.is_component.is_(False))
    if identity: query = query.where(SKU.id == identity)
    if user['tenant_id'] != 'demo': query = query.where(SKU.code.not_in(DEMO_CODES))
    # Shared finance facts have no SKU. Defensive exclusion also covers old
    # synthetic registry entries; no real product is built from a fact label.
    query = query.where(SKU.code.not_in(('shared', '__shared__')))
    query = query.where(SKU.name.not_in(('Общие расходы', 'Общие расходы площадок', 'Нераспределённые расходы')))
    return list(db.scalars(query.order_by(SKU.name, SKU.id)))


def get(db, user, identity):
    rows = catalog(db, user, '', identity)
    if not rows: raise HTTPException(404, 'Товар не найден')
    return rows[0]


def attributes(db, user, skus):
    tenant = user['tenant_id']; ids = [s.id for s in skus]
    details = {d.sku_id: d for d in db.scalars(select(WorkspaceProductDetail).where(
        WorkspaceProductDetail.tenant_id == tenant, WorkspaceProductDetail.sku_id.in_(ids)))}
    accounts = dict(db.execute(select(Account.id, Account.provider).where(Account.tenant_id == tenant)).all())
    channels = {s.id: set() for s in skus}
    for offer in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.in_(ids))):
        if offer.account_id in accounts: channels[offer.sku_id].add(accounts[offer.account_id])
    return details, channels


def fact_map(db, user, window, dimensions=('sku',), provider='all', metrics=None, identity=None, revenue_metric='revenue'):
    selected = [revenue_metric if k == 'revenue' else k for k in (metrics or ['revenue', 'units'])]
    rows, total = core.aggregate(db, user, window, dimensions, provider, selected,
                                 filters={'sku': [identity]} if identity else None)
    if revenue_metric != 'revenue':
        for values in [total, *(r['metrics'] for r in rows)]:
            if revenue_metric in values: values['revenue'] = values.pop(revenue_metric)
    for row in rows:
        if row['dimensions'].get('sku') is None:
            for key, value in row['metrics'].items():
                if value['known_value'] is not None and Decimal(value['known_value']):
                    total[key] = core.measure(total[key]['known_value'], False, 'нет данных: общие суммы площадки не распределены по SKU')
    return {tuple(r['dimensions'].get(k) for k in dimensions): r['metrics'] for r in rows if r['dimensions'].get('sku')}, total


def missing_metrics():
    return {m: core.measure() for m in ('revenue', 'units')}


def absent_metrics(totals, linked):
    # No transactions is a confirmed zero only with loaded provider coverage
    # and a product linked to a marketplace. Otherwise absence stays unknown.
    return {key: core.measure(Decimal(0)) if linked and value['complete'] else
            core.measure(reason=value['reason'] or core.MISSING) for key, value in totals.items()}


def classify(rows, limits=None):
    from .abc_v2 import LIMITS
    limits = LIMITS if limits is None else limits
    valid = [r for r in rows if r['revenue']['value'] is not None and Decimal(r['revenue']['value']) > 0]
    valid.sort(key=lambda r: (-Decimal(r['revenue']['value']), r['id']))
    total = sum((Decimal(r['revenue']['value']) for r in valid), Decimal(0)); cumulative = Decimal(0)
    for r in rows: r['abc'] = None; r['share'] = core.measure()
    for r in valid:
        r['abc'] = next((grade for grade, limit in limits if cumulative / total < limit / 100), 'C')
        r['share'] = core.measure((Decimal(r['revenue']['value'])*100/total).quantize(Decimal('.01')))
        cumulative += Decimal(r['revenue']['value'])
    return rows


def rankings(db, user, window, provider='all', *, revenue_metric='revenue'):
    values, totals = fact_map(db, user, window, provider=provider, revenue_metric=revenue_metric)
    skus = [sku for sku in catalog(db, user, '') if sku.status == 'active' or (sku.id,) in values]
    _, channels = attributes(db, user, skus)
    rows = [{**{k: getattr(s, k) for k in ('id', 'code', 'name')}, **values.get((s.id,), absent_metrics(totals, channels[s.id]))}
            for s in skus if provider == 'all' or provider in channels[s.id] or (s.id,) in values]
    from .abc_v2 import revenue_limits
    classify(rows, revenue_limits(db, user['tenant_id']))
    return sorted(rows, key=lambda r: (r['revenue']['value'] is None, -Decimal(r['revenue']['value'] or 0), r['id']))


def movers(db, user, window, provider='all', *, revenue_metric='revenue', compare='previous_period'):
    current, totals = fact_map(db, user, window, provider=provider, metrics=[revenue_metric, 'units'])
    old, old_totals = fact_map(db, user, reports_v3.previous_period(window, compare), provider=provider, metrics=[revenue_metric, 'units'])
    skus = [sku for sku in catalog(db, user, '')
            if sku.status == 'active' or (sku.id,) in current or (sku.id,) in old]
    details, channels = attributes(db, user, skus)
    monday = window.until-timedelta(days=window.until.weekday())
    weeks = ReportPeriod(since=monday-timedelta(days=49), until=window.until)
    weekly, _ = fact_map(db, user, weeks, ('sku', 'week'), provider,
                         revenue_metric=revenue_metric)
    result = []
    for s in skus:
        if provider != 'all' and provider not in channels[s.id] and (s.id,) not in current and (s.id,) not in old: continue
        a = current.get((s.id,), absent_metrics(totals, channels[s.id]))[revenue_metric]
        b = old.get((s.id,), absent_metrics(old_totals, channels[s.id]))[revenue_metric]
        c = core.comparison({'revenue': a}, {'revenue': b})
        result.append({**{k: getattr(s, k) for k in ('id', 'code', 'name')}, 'photo_url': details[s.id].photo_url if s.id in details else None,
            'current': a, 'previous': b, 'delta': c['delta']['revenue'], 'delta_pct': c['delta_pct']['revenue'],
            'sparkline': [{'day': weeks.since+timedelta(days=i*7), 'provider': 'all',
                'metrics': weekly.get((s.id, str(weeks.since+timedelta(days=i*7))), missing_metrics())} for i in range(8)],
            'small_base': b['value'] is not None and abs(Decimal(b['value'])) < 1000})
    return result


def content_card(card):
    return {**card, 'description_length': card['description'], 'fields': card.get('facts', []),
            'rating': core.measure((card.get('content_rating') or {}).get('rating'))}


def content_queue(db, user, data=None):
    """Shared P3 designer queue and P10a factory source."""
    data = data if data is not None else content_v2.audit(db, user)
    return [content_card(c) for c in data['items'] if c['errors'] or c['warnings']]


def prices(db, user, skus):
    if 'finance.read' not in permissions(user): return {}
    values = {}; today = core.now().astimezone(ZoneInfo('Europe/Moscow')).date()
    # Loaded price snapshots are replaced atomically by capture_prices.
    rows = db.execute(select(Offer.sku_id, Offer.unit_factor, Offer.confirmed_by,
                             MPFact.amount, MPFact.day, MPFact.raw['sizes'].label('sizes'), Account.provider)
        .join(Account, and_(Account.id == Offer.account_id, Account.tenant_id == Offer.tenant_id))
        .outerjoin(MPFact, and_(MPFact.tenant_id == Offer.tenant_id, MPFact.account_id == Offer.account_id,
                   MPFact.external_sku == Offer.external_sku, MPFact.kind == 'prices'))
        .where(Offer.tenant_id == user['tenant_id'], Offer.sku_id.in_([s.id for s in skus])))
    for price in rows:
        row = values.setdefault(price.sku_id, {'known': [], 'complete': True})
        factor = confirmed_factor(price)
        ambiguous = price.provider == 'wb' and len({str(v.get('discountedPrice', v.get('price'))) for v in price.sizes or []}) > 1
        usable = price.amount is not None and factor is not None and not ambiguous
        row['complete'] &= bool(usable and price.day and today-timedelta(days=2) <= price.day <= today)
        if usable: row['known'].append(price.amount/factor)
    return values


def listing(db, user, *, q='', status='active', provider='all', no_sales=None, has_cost=None, abc='',
            sort='name', cursor=None, limit=50, identity=None, content_data=None, category='',
            stock_level='all', attention=False, attention_reason='', direction=None, period=None, only_attention=False, lost_filter='all',
            custom_filters=(), tag=''):
    core.authorize(user, 'catalog.read')
    if has_cost is not None and 'finance.read' not in permissions(user): raise HTTPException(403, 'Нет права на себестоимость')
    window = core.period(period, db, user) if period else core.period(db=db, user=user)
    skus = catalog(db, user, status, identity)
    if tag:
        from ..site_models import ProductTag, ProductTagAssignment
        relation = ProductTagAssignment
        matches = set(db.scalars(select(relation.sku_id).join(ProductTag, and_(
            ProductTag.id == relation.tag_id, ProductTag.tenant_id == relation.tenant_id))
            .where(relation.tenant_id == user['tenant_id'], ProductTag.slug == tag, ProductTag.hidden.is_(False))))
        skus = [sku for sku in skus if sku.id in matches]
    scoped_provider = provider if period else 'all'
    details, marketplaces = attributes(db, user, skus)
    current, totals = fact_map(db, user, window, provider=scoped_provider, revenue_metric='revenue_operational')
    old, old_totals = fact_map(db, user, reports_v3.previous_period(window, 'previous_period'), provider=scoped_provider, revenue_metric='revenue_operational')
    channels, _ = fact_map(db, user, window, ('sku', 'provider'), identity=identity, provider=scoped_provider, revenue_metric='revenue_operational')
    # Eight calendar weeks, the latest ends at the visible data cutoff.
    monday = window.until-timedelta(days=window.until.weekday())
    week_window = ReportPeriod(since=monday-timedelta(days=49), until=window.until)
    weekly, _ = fact_map(db, user, week_window, ('sku', 'week'), identity=identity, provider=scoped_provider, revenue_metric='revenue_operational')
    stock = workspace_v2.metrics(db, user['tenant_id'], [s.id for s in skus], window.since, window.until, stock_only=True)
    stock_dates = dict(db.execute(select(Offer.sku_id, func.min(MPFact.updated_at)).join(MPFact,
        and_(MPFact.tenant_id == Offer.tenant_id, MPFact.account_id == Offer.account_id, MPFact.external_sku == Offer.external_sku))
        .where(Offer.tenant_id == user['tenant_id'], Offer.sku_id.in_([s.id for s in skus]), MPFact.kind == 'stocks',
               MPFact.category.in_(('quantity', 'available_stock_count'))).group_by(Offer.sku_id)).all())
    audit = content_data if content_data is not None else content_v2.audit(db, user)
    cards = {}
    for card in audit['items']:
        cards.setdefault(card['sku_id'], []).append(card)
    from .sku_lifecycle import reason_label
    rows = []
    finance = 'finance.read' in permissions(user)
    price_rows = prices(db, user, skus)
    dated_costs = DatedCosts(db, user['tenant_id'], [s.id for s in skus]) if finance else None
    for s in skus:
        values = current.get((s.id,), absent_metrics(totals, marketplaces[s.id]))
        previous = old.get((s.id,), absent_metrics(old_totals, marketplaces[s.id]))
        c = core.comparison(values, previous)
        content = cards.get(s.id, []); ratings = [(v.get('content_rating') or {}).get('rating') for v in content]
        ratings = [Decimal(str(v)) for v in ratings if v is not None]
        units = values['units']['value']
        no_sale = Decimal(units) == 0 if units is not None else True if (s.id,) not in current and totals['units']['complete'] and marketplaces[s.id] else None
        weeks = []
        for i in range(8):
            start = week_window.since+timedelta(days=i*7)
            metrics = weekly.get((s.id, str(start)), missing_metrics())
            weeks.append({'day': start, 'provider': 'all', 'metrics': metrics})
        channel_rows = []
        for p in sorted(marketplaces[s.id]):
            if scoped_provider != 'all' and p != scoped_provider: continue
            v = channels.get((s.id, p), absent_metrics(totals, True))
            share = Decimal(v['revenue']['value'])*100/Decimal(values['revenue']['value']) if v['revenue']['value'] is not None and values['revenue']['value'] and Decimal(values['revenue']['value']) > 0 else None
            channel_rows.append({'provider': p, **v, 'share': core.measure(share)})
        m = stock[s.id]
        # Inventory is a dated snapshot, not a claim of current availability.
        # Freshness stays explicit; missing cabinets and unknown pack factors
        # still prevent a complete quantity. Never fall back to SKU.stock.
        stock_channels = list(m['account_channels'].values())
        factors_known = all(c['unit_factor_confirmed'] for c in stock_channels)
        snapshot_complete = bool(stock_channels) and factors_known and all(c['stock'] is not None for c in stock_channels)
        stock_value = core.measure(m['stock'] if factors_known else None, snapshot_complete,
            'нет данных: остаток загружен не по всем кабинетам' if factors_known else 'нет данных: упаковка офферов не подтверждена')
        if snapshot_complete and not m['stock_complete']:
            stock_value['reason'] = 'Сохранённый снимок остатков устарел; требуется синхронизация'
        loaded_price = price_rows.get(s.id)
        cost = dated_costs.value(s, core.now().astimezone(ZoneInfo('Europe/Moscow')).date()) if finance else None
        if loaded_price and loaded_price['known']:
            low, high = min(loaded_price['known']), max(loaded_price['known'])
            price = core.measure(low, loaded_price['complete'], 'нет данных: цена устарела или загружена не по всем офферам')
            price_max = core.measure(high, loaded_price['complete'], 'нет данных: цена устарела или загружена не по всем офферам')
            price_basis = 'цены офферов за единицу каталога: минимум и максимум'
        else:
            price = price_max = core.redact(user, core.measure(s.price if s.price else None))
            price_basis = 'цена справочника; цены офферов недоступны'
        card_names = {}
        for card in content:
            if card.get('card_name'):
                card_names.setdefault(card['provider'], set()).add(card['card_name'])
        rows.append({'status_reason_label': reason_label(s),
            'marketplace_names': {key: sorted(names) for key, names in card_names.items()},
            **{k: getattr(s, k) for k in ('id', 'code', 'name', 'category', 'brand', 'status', 'is_component', 'status_reason', 'status_note', 'resume_on')},
            'photo_url': details[s.id].photo_url if s.id in details else next((v['photo_url'] for v in content if v.get('photo_url')), None),
            'marketplaces': sorted(marketplaces[s.id]), **values, 'change': c['delta']['revenue'], 'change_pct': c['delta_pct']['revenue'],
            'sparkline': weeks, 'channels': channel_rows, 'stock': stock_value,
            'stock_as_of': stock_dates.get(s.id),
            'stock_stale': any(c['stock'] is not None and not c['stock_fresh'] for c in stock_channels),
            'price': price, 'price_max': price_max, 'price_basis': price_basis,
            'cost': core.redact(user, core.measure(cost)), 'has_cost': cost is not None if finance else None,
            'content_rating': core.measure(sum(ratings)/len(ratings) if ratings else None),
            'content_errors': sum(v['errors'] for v in content) if content else None, 'no_sales_30d': no_sale})
    from . import attention_rules
    from .explain.products import annotate_product
    thresholds = attention_rules.read(db, user)
    from . import lost_revenue
    loss_window = core.period(period, db, user) if period else lost_revenue.default_period(db, user, provider)
    loss, _ = lost_revenue.by_product(db, user, [row['id'] for row in rows], loss_window, provider)
    for row in rows:
        row['lost_revenue'] = loss[row['id']]
        annotate_product(thresholds, row)
    from .abc_v2 import revenue_limits
    classify(rows, revenue_limits(db, user['tenant_id']))
    categories = sorted({r['category'] for r in rows if r['category']})
    if attention or attention_reason:
        from .attention_v2 import flags
        flagged = flags(db, user)
    else:
        flagged = {}
    rows = [r for r in rows if (not q or q.casefold() in (r['name']+' '+r['code']).casefold()) and
            (provider == 'all' or provider in r['marketplaces']) and (no_sales is None or r['no_sales_30d'] == no_sales) and
            (has_cost is None or r['has_cost'] == has_cost) and (not abc or r['abc'] == abc) and
            (not category or r['category'] == category) and
            (not attention or flagged.get(r['id']) or r['content_errors']) and
            (not attention_reason or (r['content_errors'] is None if attention_reason == 'missing_content' else any(flag['key'] == attention_reason for flag in flagged.get(r['id'], [])))) and
            (stock_level == 'all' or r['stock']['value'] is not None and
             (Decimal(r['stock']['value']) == 0 if stock_level == 'none' else
              0 < Decimal(r['stock']['value']) <= 10 if stock_level == 'low' else Decimal(r['stock']['value']) > 10))]
    loss_key = 'amount' if finance else 'units'
    if lost_filter != 'all':
        rows = [row for row in rows if
                (Decimal(row['lost_revenue'][loss_key]['value'] or '0') > 0 if lost_filter == 'positive'
                 else row['lost_revenue'][loss_key]['value'] is None if lost_filter == 'missing'
                 else row['lost_revenue']['attention'] is not None)]
    conditions = customization.value_filters(db, user, 'product', SKU.id, custom_filters)
    if conditions:
        matching = set(db.scalars(select(SKU.id).where(SKU.tenant_id == user['tenant_id'], *conditions)))
        rows = [row for row in rows if row['id'] in matching]
    marked = [row for row in rows if row.get('attention')]
    if only_attention:
        rows = marked
    descending = direction == 'desc' if direction else sort != 'name'
    def key(row):
        if sort == 'name': return (False, row['name'].casefold(), row['id'])
        value = row['lost_revenue'][loss_key]['value'] if sort == 'lost_revenue' else row[sort]['value']
        return (value is None, Decimal(value) * (-1 if descending else 1) if value is not None else Decimal(0), row['id'])
    rows.sort(key=key, reverse=sort == 'name' and descending); total = len(rows)
    filters = [q, status, provider, no_sales, has_cost, abc, sort, bool(period), str(window.since), str(window.until),
               identity, category, stock_level, attention, attention_reason, direction, only_attention, lost_filter]
    if tag:
        filters.append({'tag': tag})
    if custom_filters:
        filters.append([f.model_dump() for f in custom_filters])
    scope = core.cursor_scope(user, 'products', filters)
    after = core.decode_cursor(cursor, scope)
    if after is not None:
        try:
            if len(after) != 3 or type(after[0]) is not bool or not isinstance(after[2], str): raise ValueError()
            after = (after[0], str(after[1]) if sort == 'name' else Decimal(after[1]), after[2])
            if sort != 'name' and not after[1].is_finite(): raise ValueError()
        except (ValueError, TypeError, ArithmeticError): raise HTTPException(422, 'Неверный курсор товаров') from None
        rows = [r for r in rows if (key(r) < after if sort == 'name' and descending else key(r) > after)]
    page = rows[:limit]
    return {'items': page, 'total': total, 'attention_total': len(marked), 'period': window, 'lost_revenue_period': loss_window, 'categories': categories,
            'next_cursor': core.encode_cursor(scope, list(key(page[-1]))) if len(rows) > limit else None}


def timeline(db, user, identity):
    core.authorize(user, 'catalog.read'); get(db, user, identity)
    data = product_log_v2.changes(db, user, identity)
    items = [{**r, 'actor': r.get('who')} for r in data['items']]
    if 'finance.read' not in permissions(user):
        for row in items: row['lines'] = [line for line in row['lines'] if '₽' not in line]
    return {**data, 'items': items}


def detail(db, user, identity, *, period=None, provider='all'):
    core.authorize(user, 'catalog.read'); get(db, user, identity)
    window = core.period(db=db, user=user)
    content = content_v2.audit(db, user)
    page = listing(db, user, status='', identity=identity, content_data=content)
    if period or provider != 'all':
        from . import lost_revenue
        page['lost_revenue_period'] = core.period(period or '28d', db, user)
        loss, _ = lost_revenue.by_product(db, user, [identity], page['lost_revenue_period'], provider)
        page['items'][0]['lost_revenue'] = loss[identity]
    product = page['items'][0]
    cards = [content_card(c) for c in content['items'] if c['sku_id'] == identity]
    # ABC is defined against the full active assortment, including in detail.
    product['abc'] = next((r['abc'] for r in rankings(db, user, window, revenue_metric='revenue_operational') if r['id'] == identity), None)
    fields = {}
    for card in cards:
        for f in [{'label': 'Название', 'value': card['name']}, *card['fields']]:
            fields.setdefault(f['label'], {})[card['provider']+':'+card['external_id']] = f['value']
    differences = [{'field': k, 'values': values} for k, values in fields.items() if len(set(values.values())) > 1]
    sales_window = core.period(period, db, user) if period else core.period('90d', db=db, user=user)
    days, _ = core.aggregate(db, user, sales_window, ['day', 'provider'], provider=provider, filters={'sku': [identity]}, metrics=['revenue_operational', 'units'])
    weeks, _ = core.aggregate(db, user, sales_window, ['week', 'provider'], provider=provider, filters={'sku': [identity]}, metrics=['revenue_operational', 'units'])
    for r in [*days, *weeks]: r['metrics']['revenue'] = r['metrics'].pop('revenue_operational')
    _, economics = core.aggregate(db, user, window, filters={'sku': [identity]},
        metrics=['revenue', 'units', 'cogs', 'commission', 'logistics', 'ads', 'profit_known', 'margin'])
    offer_economics = []
    if 'finance.read' in permissions(user):
        from . import product_economics, platform_snapshots
        data = platform_snapshots.read(db, user, 'product_economics', {'month': str(window.until)[:7]},
            lambda: product_economics.sources(db, user, str(window.until)[:7]))
        offer_economics = [{**r, **{k: core.measure(r.get(k), r.get('price_fresh', False) and r.get('history', {}).get('complete', False))
            for k in ('price', 'unit_cost', 'expenses', 'profit', 'margin')}} for r in data['items'] if r['sku_id'] == identity]
    tasks = tasks_v2.for_product(db, user, identity)['open']
    from .platform_product_sections import sections
    extra = sections(db, user, identity, cards)
    fields = {}
    for card in extra['content']:
        for f in [{'label': 'Название', 'value': card['name']}, {'label': 'Описание', 'value': card.get('description_text')}, *card['fields']]:
            fields.setdefault(f['label'], {})[card['provider']+':'+card['external_id']] = f['value']
    differences = [{'field': k, 'values': values} for k, values in fields.items() if len(set(values.values())) > 1]
    sales_providers = ('wb', 'ozon', 'ym') if provider == 'all' else (provider,)
    daily = {(str(r['dimensions']['day']), r['dimensions']['provider']): r['metrics'] for r in days}
    return {**extra, 'sales_period': sales_window, 'product_period': window, 'lost_revenue_period': page['lost_revenue_period'],
        'weekly': [{'day': r['dimensions']['week'], 'provider': r['dimensions']['provider'], 'metrics': r['metrics']} for r in weeks],
        'product': product, 'content': extra['content'], 'content_reason': content['limitation'] if not cards else None,
        'differences': differences, 'daily': [{'day': day, 'provider': provider, 'metrics': daily.get((str(day), provider), missing_metrics())}
            for i in range((sales_window.until-sales_window.since).days+1) for day in [sales_window.since+timedelta(days=i)] for provider in sales_providers],
        'economics': economics, 'offer_economics': offer_economics, 'tasks': tasks, 'timeline': timeline(db, user, identity),
        'computed_at': data['computed_at'] if 'finance.read' in permissions(user) else None,
        'refreshing': data['refreshing'] if 'finance.read' in permissions(user) else False}
