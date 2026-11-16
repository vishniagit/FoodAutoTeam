"""P4 projections over stored catalogs, stock, dated costs and readiness."""
from fastapi import HTTPException
from sqlalchemy import select
from ..security import permissions
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer
from ..calculation_models import ProductCostVersion
from . import platform_products as products, platform_core as core, content_v2, stock_v2, quality_docs_v2, readiness_v2


def offers(db, user):
    accounts = dict(db.execute(select(Account.id, Account.provider).where(Account.tenant_id == user['tenant_id'])).all())
    return [{'id': o.id, 'provider': accounts[o.account_id], 'external_id': o.external_sku,
             'article': o.article, 'name': o.name, 'sku_id': o.sku_id, 'unit_factor': o.unit_factor,
             'confirmed': bool(o.confirmed_by)}
            for o in db.scalars(select(Offer).where(Offer.tenant_id == user['tenant_id']).order_by(Offer.id))
            if o.account_id in accounts]


def matching(db, user):
    core.authorize(user, 'catalog.read')
    skus = {s.id: s for s in products.catalog(db, user, '')}
    rows = offers(db, user)
    linked = {}
    aliases = []
    for o in rows:
        linked.setdefault(o['sku_id'], set()).add(o['provider'])
        sku = skus.get(o['sku_id'])
        if sku and o['article'] and o['article'].strip().casefold() != sku.code.strip().casefold():
            aliases.append({'id': sku.id, 'code': sku.code, 'name': sku.name,
                **{k: o[k] for k in ('article', 'provider', 'external_id')}})
    return {'missing': [{'id': s.id, 'code': s.code, 'name': s.name,
                'providers': [p for p in ('wb', 'ozon', 'ym') if p not in linked.get(s.id, set())]}
                for s in skus.values() if len(linked.get(s.id, set())) < 3],
            'unlinked': [o for o in rows if not o['sku_id'] or o['sku_id'] not in skus],
            'aliases': aliases, 'reason': None if skus or rows else 'нет данных: каталог и офферы не загружены'}


def sections(db, user, identity, cards):
    own = [o for o in offers(db, user) if o['sku_id'] == identity]
    # Full text stays in P4; content_v2 continues to own its quality checks.
    raw = {}
    for (account, external), (card, _) in content_v2.latest_cards(db, user['tenant_id']).items():
        raw[('wb', account, external)] = (card.get('description'),
            [{'label': str(a.get('name') or a.get('id')), 'value': ', '.join(map(str, a['value'])) if isinstance(a.get('value'), list) else content_v2.first(a.get('value'))}
             for a in card.get('characteristics') or []])
    for (account, external), (_, card, _, _) in content_v2.ozon_cards(db, user['tenant_id']).items():
        attributes = card.get('attributes') or []
        text = next((', '.join(str(v.get('value') or '') for v in a.get('values') or [])
                     for a in attributes if a.get('id') == content_v2.OZON_DESCRIPTION), None)
        raw[('ozon', account, external)] = (content_v2.plain(text),
            [{'label': str(a.get('name') or a.get('id')), 'value': ', '.join(str(v.get('value') or '') for v in a.get('values') or []) or None}
             for a in attributes])
    for card in cards:
        text, fields = raw.get((card['provider'], card.get('account_id'), card['external_id']), (None, []))
        card.update(description_text=text or None, description_reason=None if text else 'нет данных: описание не загружено',
                    fields=[*card['fields'], *[f for f in fields if f['label'] not in {x['label'] for x in card['fields']} ]])
    for account, _, rows in content_v2.latest_rows(db, user['tenant_id'], 'ym'):
        ids = {o['external_id'] for o in own if o['provider'] == 'ym'}
        for row in rows:
            card = row.get('offer') or {}
            external = str(card.get('offerId') or '')
            if external not in ids: continue
            text = card.get('description')
            cards.append({'sku_id': identity, 'provider': 'ym', 'external_id': external,
                'name': card.get('name') or '', 'photo_url': next(iter(card.get('pictures') or []), None),
                'photos': len(card.get('pictures') or []), 'description_length': len(text or ''),
                'description_text': text, 'description_reason': None if text else 'нет данных: описание не загружено',
                'rating': core.measure(), 'issues': [],
                'fields': [{'label': str(p.get('name') or p.get('id')), 'value': str(p.get('value') or '') or None}
                           for p in card.get('parameterValues') or []]})
    stocks = []
    for p in stock_v2.overview(db, user)['products']:
        if p['id'] != identity: continue
        for region in p['regions']:
            stocks.append({'provider': p['provider'], 'warehouse': region['name'],
                'quantity': core.measure(region['available'], p['quantity_complete'],
                    'нет данных: остатки устарели или упаковка не подтверждена')})
    finance = 'finance.read' in permissions(user)
    costs = [{'effective_on': r.effective_on, 'version': r.version, 'unit_cost': core.measure(r.unit_cost),
              'unit': r.unit, 'source_ref': r.source_ref}
             for r in db.scalars(select(ProductCostVersion).where(ProductCostVersion.tenant_id == user['tenant_id'],
                ProductCostVersion.sku_id == identity, ProductCostVersion.state == 'confirmed')
                .order_by(ProductCostVersion.effective_on.desc(), ProductCostVersion.version.desc()))] if finance else []
    documents = []
    if 'compliance.read' in permissions(user):
        doc = next((p for p in quality_docs_v2.listing(db, user)['items'] if p['sku_id'] == identity), None)
        documents = doc['documents'] if doc else []
    readiness = readiness_v2.listing(db, user)
    labels = {c['key']: c['label'] for c in readiness['checks']}
    ready = next((p for p in readiness['items'] if p['sku_id'] == identity), None)
    return {'offers': own, 'content': cards, 'stocks': stocks,
        'stock_reason': None if stocks else 'нет данных: остатки по складам не загружены',
        'cost_history': costs, 'cost_reason': core.REDACTED if not finance else None if costs else 'нет данных: датированные версии себестоимости не заведены; текущая цена приведена в обзоре',
        'quality': {'documents': documents, 'checks': [{**c, 'label': labels[c['key']]} for c in ready['checks']] if ready else [],
            'reason': 'нет данных: нет права на документы качества' if 'compliance.read' not in permissions(user) else
                None if documents else 'нет данных: документы качества не загружены'}}


def export(db, user, ids):
    from decimal import Decimal
    from ..platform_models import PlatformUserPrefs
    from . import xlsx_export as xl
    from .platform_table_export import columns as displayed
    if len(ids) != len(set(ids)): raise HTTPException(422, 'Повторяющиеся товары')
    listing = products.listing(db, user, status='', limit=100000)
    chosen = {r['id']: r for r in listing['items'] if r['id'] in ids}
    if len(chosen) != len(ids): raise HTTPException(404, 'Один из товаров не найден')
    finance = 'finance.read' in permissions(user)
    labels = {'name': 'Название', 'revenue': 'Выручка за 30 дней', 'change': 'Изменение, %',
              'trend': '8 недель', 'channels': 'Площадки', 'stock': 'Остаток', 'status': 'Статус'}
    allowed = [key for key in labels if finance or key not in ('revenue', 'change', 'channels')]
    stored = db.get(PlatformUserPrefs, (user['tenant_id'], user['id']))
    preferences = stored.prefs if stored and isinstance(stored.prefs, dict) else {}
    product_prefs = preferences.get('products', {})
    current = product_prefs.get('current', {}) if isinstance(product_prefs, dict) else {}
    preset = current.get('columns', list(labels)[1:]) if isinstance(current, dict) else list(labels)[1:]
    columns = displayed(db, user, 'products.registry', allowed, labels, known=set(allowed),
                        default_visible=['name', *[key for key in preset if key in allowed]])
    def measure(value):
        raw = value.get('value') if isinstance(value, dict) else None
        return Decimal(str(raw)) if raw is not None else (value.get("reason") or "нет данных") if isinstance(value, dict) else "нет данных"
    def point_text(point):
        names = {'revenue': 'Выручка', 'units': 'Шт.'}
        return str(point['day']) + ': ' + ', '.join(
            names.get(key, key) + ': ' + str(metric.get('value') if metric.get('value') is not None else metric.get('reason') or 'нет данных')
            for key, metric in point.get('metrics', {}).items() if finance or key != 'revenue')
    states = {'active': 'Активен', 'draft': 'Черновик', 'archived': 'Архив'}
    names = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}
    rows = []
    for identity in ids:
        product = chosen[identity]
        rows.append({'name': product['name'], 'revenue': measure(product['revenue']),
            'change': measure(product['change_pct']), 'stock': measure(product['stock']),
            'status': states.get(product['status'], product['status']),
            'trend': '; '.join(point_text(point) for point in product['sparkline']),
            'channels': '; '.join(names.get(channel['provider'], channel['provider']) + ': ' + str(
                channel['revenue'].get('value') if channel['revenue'].get('value') is not None else channel['revenue'].get('reason') or 'нет данных')
                for channel in product['channels'])})
    book = xl.workbook()
    xl.sheet(book, 'Товары', rows, columns, labels, kinds={'revenue': 'money', 'stock': 'number', 'change': 'percent'})
    return xl.finish(db, user, book, 'Товары.xlsx', {'Период': listing['period'], 'Основание': 'Видимые столбцы реестра товаров'},
                     action='platform.products.exported', filters={'ids': ids}).json()
