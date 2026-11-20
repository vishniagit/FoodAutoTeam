"""Catalog, matching and inventory evidence scoped to the actor's organization."""
from sqlalchemy import select

from ...marketplace_work_models import MarketplaceFact as Fact, MarketplaceOffer as Offer, MarketplaceAccount as Account
from .. import platform_core as core, platform_products, platform_product_sections
from ..offer_units import confirmed_factor
from .common import PROVIDERS, bad, gap, keys, link
from .drill import choose, dated_key, entry, financial, freshness, hidden, identity, mark, note, path_response
from .supply import stock_warning

LABELS = {'stock': ('Остаток', 'шт'), 'units': ('Продажи', 'шт'), 'revenue': ('Выручка', '₽'),
          'missing': ('Товары без сопоставления на всех площадках', 'шт'), 'unlinked': ('Несопоставленные офферы', 'шт'),
          'aliases': ('Отличия артикулов', 'шт'), 'quality': ('Пройденные проверки качества', 'шт')}
ROUTE = '/products'


def annotate_product(settings, row):
    stale = freshness(settings, 'stock', row.get('stock_as_of'))
    warning = stock_warning(settings, row['stock']['value'] if row['stock']['complete'] else None, stale=stale)
    if warning:
        mark(row['stock'], warning)
        mark(row, warning)
    return row


def explain(db, user, body, settings):
    keys(body, {'sku', 'provider'})
    core.authorize(user, 'catalog.read')
    metric = body.metric
    if metric not in LABELS:
        bad()
    label, unit = LABELS[metric]
    sku_id = identity(body, 'sku')
    provider = choose(body, 'provider', PROVIDERS, 'all')
    if sku_id:
        platform_products.get(db, user, sku_id)
    if unit == '₽' and not financial(user):
        return hidden(body, label, unit)
    products = {row.id: row for row in platform_products.catalog(db, user, '', sku_id)}
    if metric in ('missing', 'unlinked', 'aliases'):
        return matching(db, user, body, label, unit, products)
    source = 'Каталог и офферы'
    href = link(ROUTE + ('/' + sku_id if sku_id else ''), tab='quality' if metric == 'quality' else 'overview')
    records, reasons = [], []
    value = None
    warning = None
    if metric == 'stock':
        from ..workspace_v2 import metrics
        stock = metrics(db, user['tenant_id'], list(products), body.period.since, body.period.until, stock_only=True)
        tenant = user['tenant_id']
        rows = db.execute(select(Offer, Account.provider, Fact).join(Account, (Account.id == Offer.account_id)
            & (Account.tenant_id == Offer.tenant_id)).join(Fact, (Fact.tenant_id == tenant)
            & (Fact.account_id == Offer.account_id) & (Fact.external_sku == Offer.external_sku))
            .where(Offer.tenant_id == tenant, Offer.sku_id.in_(products), Fact.kind == 'stocks',
                   Fact.category.in_(('quantity', 'available_stock_count'))).order_by(Offer.id, Fact.day, Fact.id))
        source = 'Снимки остатков офферов'
        for offer, market, fact in rows:
            if provider != 'all' and market != provider:
                continue
            product = products[offer.sku_id]
            factor = confirmed_factor(offer)
            quantity = fact.quantity * factor if fact.quantity is not None and factor is not None else None
            place = fact.warehouse or PROVIDERS[market]
            signal = stock_warning(settings, quantity, stale=freshness(settings, 'stock', fact.updated_at))
            records.append(entry([(product.category, product.category or 'Без категории'), (product.id, product.name),
                (offer.id, offer.article or offer.external_sku), (f'{market}:{place}', place)],
                fact.id, place, quantity, source, day=fact.day, href=href, attention=signal))
        if sku_id and provider == 'all':
            row = stock[sku_id]
            channels = list(row['account_channels'].values())
            factors_known = all(c['unit_factor_confirmed'] for c in channels)
            complete = bool(channels) and factors_known and all(c['stock'] is not None for c in channels)
            value = row['stock'] if complete or (records and row['stock']) else None
            if not complete:
                if value is not None:
                    label = 'Известная часть остатка'
                reasons.append(gap('Нет данных об остатке или единицах упаковки по всем кабинетам', href))
            warning = stock_warning(settings, value if row['stock_complete'] else None)
    elif metric == 'quality':
        if not sku_id:
            bad()
        details = platform_products.detail(db, user, sku_id)
        product = products[sku_id]
        source = 'Проверки готовности и карточки товара'
        checks = details['quality']['checks']
        records = [entry([(product.category, product.category or 'Без категории'), (sku_id, product.name),
            (None, 'Карточка товара'), (None, 'Каталог')], row['key'], row['label'], int(row['ok']), source, href=href)
            for row in checks]
        value = sum(r.row.value for r in records) if records else None
        if details['quality']['reason']:
            reasons.append(gap(details['quality']['reason'], href))
        product_view = details['product']
        if not product_view['photo_url']:
            reasons.append(gap('Нет данных: фото', href))
        if financial(user) and product_view['cost']['value'] is None:
            reasons.append(gap('Нет данных: себестоимость', href))
        present = any(field.get('value') for card in details['content'] for field in card['fields']
                      if 'состав' in field['label'].casefold())
        if not present:
            reasons.append(gap('Нет данных: состав', href))
    else:
        source = 'Витрина продаж по дням'
        metric_key = 'revenue_operational' if metric == 'revenue' else metric
        rows, totals = core.aggregate(db, user, body.period, ('sku', 'provider', 'day'), provider,
                                     metrics=[metric_key], filters={'sku': [sku_id]} if sku_id else None)
        value = totals[metric_key]['value']
        for row in rows:
            dimensions = row['dimensions']
            product = products.get(dimensions['sku'])
            if not product:
                continue
            market, day = dimensions['provider'], dimensions['day']
            records.append(entry([(product.category, product.category or 'Без категории'), (product.id, product.name),
                (None, 'Продажи по SKU'), (market, PROVIDERS[market])], f'{product.id}:{market}:{day}',
                dated_key(day)[1], row['metrics'][metric_key]['value'], source, day=day, href=href))
    options = {'value': value} if metric != 'stock' or sku_id and provider == 'all' else {}
    return path_response(body, label, unit, ('category', 'sku', 'offer', 'provider'), records,
                         href=href, notes=[note(source, href)], gaps=reasons, warning=warning, **options)


def matching(db, user, body, label, unit, products):
    data = platform_product_sections.matching(db, user)
    metric = body.metric
    href = link(ROUTE, tab='matching')
    records = []
    for row in data[metric]:
        sku = row.get('sku_id') if metric == 'unlinked' else row['id']
        product = products.get(sku)
        if body.filters.get('sku') and product is None:
            continue
        title = row['name'] or row.get('article') or row['id']
        provider = row.get('provider')
        records.append(entry([(product.category if product else None, product.category if product and product.category else 'Без категории'),
            (product.id if product else None, product.name if product else 'Товар не сопоставлен'),
            (row['id'] if metric == 'unlinked' else row.get('external_id'), row.get('article') or 'Оффер отсутствует'),
            (provider, PROVIDERS.get(provider, 'Площадки без оффера'))], row.get('external_id') or row['id'],
            title, 1, 'Сопоставление каталога', href=href))
    return path_response(body, label, unit, ('category', 'sku', 'offer', 'provider'), records,
        value=len(records) if not data['reason'] else None, href=href, gaps=[gap(data['reason'], href)] if data['reason'] else [])
