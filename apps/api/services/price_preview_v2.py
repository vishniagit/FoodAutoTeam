"""What a new price changes for one product: payout per unit, profit, the
Ozon price index and the sales needed to keep the same profit. Read-only;
the price itself is changed by the manager in the marketplace cabinet.

The client recalculates for any typed price from the coefficients returned
here: payout = price × realised × keep − fixed. WB payout (forPay) is before logistics,
so it is proportional to the price (fixed = 0). Ozon payout already has
delivery deducted: keep is 1 − commission, fixed is what remains."""
from datetime import timedelta
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select
from . import calc_settings
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from .marketplace_reports import today as moscow_today
from .money_v2 import catalog, PROVIDERS
from .prices_v2 import overview, ozon_units



def history(db, tenant, sku_id, offers, accounts):
    """Units and average seller price per week and marketplace, oldest first."""
    end = moscow_today()-timedelta(days=1)
    windows = {account.provider: calc_settings.get(db, tenant, 'channels.price_preview_weeks', account.provider)
             for account in accounts.values()}
    count = max(windows.values(), default=calc_settings.get(db, tenant, 'channels.price_preview_weeks'))
    start = end-timedelta(days=7*count-1)
    mine = {(a, e) for (a, e), o in offers.items() if o.sku_id == sku_id}
    if not mine: return []
    weeks = {}
    for account_id, external, day, raw in db.execute(select(Fact.account_id, Fact.external_sku, Fact.day, Fact.raw).where(
            Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale', Fact.day >= start, Fact.day <= end,
            Fact.external_sku.in_({e for _, e in mine}))):
        if (account_id, external) not in mine or account_id not in accounts: continue
        provider, raw = accounts[account_id].provider, raw or {}
        if day < end-timedelta(days=7*windows[provider]-1): continue
        if provider == 'wb': units, seller = 1, abs(Decimal(str(raw.get('priceWithDisc') or 0)))
        else: units, seller, _, _ = ozon_units(raw, external)
        if not units: continue
        index = (day-start).days//7
        bucket = weeks.setdefault((index, provider), [0, Decimal(0)])
        bucket[0] += units; bucket[1] += seller
    result = []
    for i in range(count):
        since = start+timedelta(days=7*i)
        row = {'since': str(since), 'until': str(since+timedelta(days=6)), 'channels': {}}
        for (index, provider), (units, total) in weeks.items():
            if index == i: row['channels'][provider] = {'units': units, 'price': str((total/units).quantize(Decimal('1')))}
        result.append(row)
    return result


def change_task(db, user, sku_id, provider, price, note):
    """A task for the marketplace manager to set the price in the cabinet."""
    from .operations import exception_task
    from .audit import log
    from ..models import SKU
    product = db.scalar(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id == sku_id))
    if product is not None and product.status in ('paused', 'archived'): raise HTTPException(422, 'Товар отключён (пауза или выведен): закупка и изменение цены недоступны')
    data = preview(db, user, sku_id)
    matches = [c for c in data['channels'] if c['provider'] == provider]
    if len(matches) > 1: raise HTTPException(422, 'У товара несколько предложений: выберите кабинет и комплектацию в экономике товаров')
    channel = next(iter(matches), None)
    if not channel: raise HTTPException(422, 'Нет продаж товара на этой площадке — не с чем сравнить')
    if channel['current_price'] is None: raise HTTPException(422, 'Загрузите текущую цену предложения перед созданием задачи')
    title = f'Изменить цену на {channel["name"]}: {data["name"]} — {channel["current_price"]} → {price} ₽'+(f'. {note}' if note else '')
    task = exception_task(db, user['tenant_id'], 'v2.price', sku_id+':'+provider, title, 'marketplace_manager')
    if task.title != title[:200] and task.id: task.title = title[:200]; task.version += 1
    db.flush()
    log(db, user, 'price.change_task', {'sku_id': sku_id, 'provider': provider, 'from': channel['current_price'], 'to': price, 'task_id': task.id})
    return task


def preview(db, user, sku_id):
    tenant = user['tenant_id']
    rows = [p for p in overview(db, user)['items'] if p['id'] == sku_id]
    offers, skus, photos = catalog(db, tenant)
    if sku_id not in skus: raise HTTPException(404, 'Товар не найден')
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    sku = skus[sku_id]
    channels = []
    for p in rows:
        seller = Decimal(p['seller_price']) if p.get('seller_price') else None
        payout = Decimal(p['payout']) if p.get('payout') else None
        price = Decimal(p['current_price']) if p.get('current_price') else seller
        if not seller or payout is None or not price: continue
        if p['provider'] == 'ozon' and p.get('commission_percent'):
            keep = 1-Decimal(str(p['commission_percent']))/100
            fixed = seller*keep-payout
        else:
            keep, fixed = payout/seller, Decimal(0)
        weekly = p['units'] if p['recent'] else round(p['units_before']/3)
        item = {'provider': p['provider'], 'name': PROVIDERS.get(p['provider'], p['provider']), 'current_price': str(price.quantize(Decimal('1'))),
                'seller_price': p['seller_price'], 'buyer_price': p.get('buyer_price'), 'payout': p['payout'], 'units_week': weekly,
                # Share of the set price the seller actually gets after promotions.
                'realised': str((seller/price).quantize(Decimal('.0001'))),
                'keep': str(keep.quantize(Decimal('.0001'))), 'fixed': str(fixed.quantize(Decimal('1'))),
                'buyer_ratio': str((Decimal(p['buyer_price'])/seller).quantize(Decimal('.0001'))) if p.get('buyer_price') else None,
                'commission_percent': p.get('commission_percent'), 'actions': p.get('actions') or []}
        if 'cost' in p: item['cost'] = p['cost']
        if p['provider'] == 'ozon' and p.get('index_value'):
            item['index'] = {'value': p['index_value'], 'color': p.get('price_index'), 'label': p.get('price_index_label'),
                             'external_price': p.get('external_price'), 'external_source': p.get('external_source'),
                             'wb_price': None}
        channels.append(item)
    channels.sort(key=lambda c: c['provider'], reverse=True)
    wb_channel = next((c for c in channels if c['provider'] == 'wb'), None)
    for c in channels:
        if c.get('index') and c['index']['external_source'] == 'own' and wb_channel: c['index']['wb_price'] = wb_channel['current_price']
    from ..security import permissions
    if 'finance.read' in permissions(user):
        from . import product_economics
        month = str(moscow_today())[:7]
        common = product_economics.sources(db, user, month)
        counts = {p: sum(o.sku_id == sku_id and accounts.get(o.account_id) is not None and accounts[o.account_id].provider == p for o in offers.values()) for p in PROVIDERS}
        previous = {c['provider']: c for c in channels}
        channels = []
        fresh_wb_prices = []
        for row in common['items']:
            if row['sku_id'] != sku_id: continue
            old = previous.get(row['provider'], {}) if counts[row['provider']] == 1 else {}
            complete = row['price_fresh'] and row['expenses'] is not None and row['factor'] is not None
            if row['provider'] == 'wb' and row['price_fresh']:
                fresh_wb_prices.append(row['price'])
            channels.append({'provider': row['provider'], 'offer_id': row['offer_id'],
                'name': PROVIDERS.get(row['provider'], row['provider'])+' · '+row['account']+' · '+row['external_sku'],
                'current_price': row['price'], 'seller_price': row['history']['average_sale_price'],
                'payout': product_economics.serial_money(Decimal(row['price'])-Decimal(row['expenses'])) if complete else None,
                'cost': row['unit_cost'], 'buyer_price': old.get('buyer_price'), 'buyer_ratio': old.get('buyer_ratio'),
                'units_week': float(Decimal(row['history']['units'])/4) if row['history']['units'] is not None else 0,
                'realised': '1', 'keep': str(1-Decimal(row['expense_percent'])/100) if complete else None,
                'fixed': row['expense_fixed'] if complete else None, 'commission_percent': old.get('commission_percent'),
                'actions': old.get('actions', []), 'complete': complete, 'includes_logistics': complete,
                'missing_actions': row['actions'], 'price_loaded_at': row['price_loaded_at'],
                **({'index': old['index']} if old.get('index') else {})})
        channels.sort(key=lambda c: (c['provider'], c['name'], c['offer_id']), reverse=True)
        for channel in channels:
            if channel.get('index') and channel['index']['external_source'] == 'own':
                # A past sale price must not masquerade as the current WB price.
                channel['index']['wb_price'] = fresh_wb_prices[0] if counts['wb'] == 1 and len(fresh_wb_prices) == 1 else None
    return {'id': sku_id, 'name': sku.name, 'code': sku.code, 'photo_url': photos.get(sku_id), 'channels': channels,
            'history': history(db, tenant, sku_id, offers, accounts), 'finance': any(c.get('cost') for c in channels)}
