"""P4 projections over stored catalogs, stock, dated costs and readiness."""
import base64
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED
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
    core.authorize(user, 'catalog.read')
    if len(ids) != len(set(ids)): raise HTTPException(422, 'Повторяющиеся товары')
    rows = products.listing(db, user, status='', limit=100000)['items']
    chosen = {r['id']: r for r in rows if r['id'] in ids}
    if len(chosen) != len(ids): raise HTTPException(404, 'Один из товаров не найден')
    finance = 'finance.read' in permissions(user)
    columns = [('code', 'Код'), ('name', 'Название'), ('status', 'Статус'), ('stock', 'Остаток'), ('units', 'Шт за 30 дней')]
    if finance: columns += [('revenue', 'Выручка за 30 дней'), ('cost', 'Себестоимость')]
    data = [[label for _, label in columns]]
    states = {'active': 'Активен', 'draft': 'Черновик', 'archived': 'Архив'}
    for identity in ids:
        values = []
        for key, _ in columns:
            value = chosen[identity][key]
            if isinstance(value, dict): value = value['value'] if value['value'] is not None else value['reason']
            if key == 'status': value = states.get(value, value)
            values.append(str(value))
        data.append(values)
    # Inline strings prevent spreadsheet formulas from user-controlled names/codes.
    sheet = ''.join('<row>'+''.join('<c t="inlineStr"><is><t xml:space="preserve">'+escape(value)+'</t></is></c>' for value in row)+'</row>' for row in data)
    buffer = BytesIO()
    with ZipFile(buffer, 'w', ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Товары" sheetId="1" r:id="r1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+sheet+'</sheetData></worksheet>')
    return {'filename': 'Товары.xlsx', 'content_base64': base64.b64encode(buffer.getvalue()).decode()}
