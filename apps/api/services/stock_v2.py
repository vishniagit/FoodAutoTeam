"""Marketplace stock by product and region.

Ozon reports stock per warehouse with its cluster (region) and its own
turnover grade. Its per-warehouse average daily sales overstate real sales,
so the sales rate comes from loaded sales of the last 28 complete days. A marketplace without stock access is
listed as missing, never as zero stock.

Both marketplaces also sell from the seller's own warehouse (FBS; WB marks
such a sale with the warehouse type «Склад продавца»). A product with no
stock in marketplace warehouses that still sold FBS in the last 7 days is
not out of stock, it is only missing from marketplace warehouses (status
'own'). Days of stock count only sales from marketplace warehouses: own
warehouse sales do not use that stock.
"""
from .marketplace_reports import today as moscow_today
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select, func
from ..models import SKU, now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceStream as Stream
from .money_v2 import catalog, PROVIDERS, per_session
from .marketplace_data_policy import STOCK_FRESH_MINUTES
from .offer_units import confirmed_factor, add_known, quality

DEFICIT = {'DEFICIT', 'WAS_DEFICIT'}
GRADES = {'DEFICIT': 'дефицит', 'WAS_DEFICIT': 'закончился', 'POPULAR': 'хорошо продаётся', 'ACTUAL': 'в норме',
          'SURPLUS': 'излишек', 'NO_SALES': 'нет продаж', 'WAS_POPULAR': 'закончился', 'WAS_ACTUAL': 'закончился',
          'WAS_SURPLUS': 'закончился', 'WAS_NO_SALES': 'нет продаж'}


def seller_schemas(db, tenant, accounts, end):
    """FBO and FBS units per offer for 28 days up to end and FBS units of its last 7 days."""
    ids = [a.id for a in accounts.values() if a.provider in ('ozon', 'wb', 'ym')]
    result = {}
    if not ids: return result
    for account_id, external, day, quantity, raw in db.execute(select(Fact.account_id, Fact.external_sku, Fact.day, Fact.quantity, Fact.raw).where(
            Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale', Fact.account_id.in_(ids),
            Fact.day > end-timedelta(days=28), Fact.day <= end)):
        raw = raw or {}
        own = raw.get('_model') == 'FBS' or raw.get('warehouseType') == 'Склад продавца' or ((raw.get('posting') or {}).get('delivery_schema') or '').lower() == 'fbs'
        item = result.setdefault((account_id, external), {'fbo': 0, 'fbs': 0, 'fbs_week': 0})
        item['fbs' if own else 'fbo'] += quantity or 0
        if own and day > end-timedelta(days=7): item['fbs_week'] += quantity or 0
    return result


@per_session(scope=lambda user: ())
def overview(db, user, provider='all'):
    tenant = user['tenant_id']
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    if provider != 'all': accounts = {k: a for k, a in accounts.items() if a.provider == provider}
    offers, skus, photos = catalog(db, tenant)
    fresh = now()-timedelta(minutes=STOCK_FRESH_MINUTES)
    rows = db.execute(select(Fact.account_id, Fact.external_sku, Fact.warehouse, Fact.quantity, Fact.raw, Fact.updated_at, Fact.day).where(
        Fact.tenant_id == tenant, Fact.kind == 'stocks', Fact.category.in_(('available_stock_count', 'quantity')))).all()
    streams = {s.account_id: s for s in db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.kind == 'stocks'))}
    sources, products, clusters = {}, {}, {}
    for account in accounts.values():
        stream = streams.get(account.id)
        sources[account.id] = {'provider': account.provider, 'name': PROVIDERS.get(account.provider, account.provider),
                               'updated_at': stream.last_success_at if stream else None, 'error': bool(stream and stream.error), 'rows': 0}
    for account_id, external, warehouse, quantity, raw, updated, snapshot_on in rows:
        account = accounts.get(account_id)
        if not account: continue
        source = sources[account_id]; source['rows'] += 1
        stale = updated is not None and updated.replace(tzinfo=None) < fresh.replace(tzinfo=None)
        offer = offers.get((account_id, external))
        if not offer or offer.sku_id not in skus: continue
        factor = confirmed_factor(offer)
        units = (quantity or 0)*factor if factor is not None else None
        raw = raw or {}
        region = raw.get('cluster_name') or warehouse or 'Склад'
        grade = raw.get('turnover_grade_cluster') or raw.get('turnover_grade') or ''
        key = (offer.sku_id, account.provider)
        item = products.setdefault(key, {'sku': offer.sku_id, 'provider': account.provider, 'available': 0, 'daily': Decimal(0), 'own': Decimal(0), 'own_week': 0, 'regions': {}, 'stale': False, 'offers': {}, 'unit_factor_confirmed': True})
        item['snapshot_on'] = max(item.get('snapshot_on', snapshot_on), snapshot_on)
        item['stale'] |= stale
        item['unit_factor_confirmed'] &= factor is not None
        raw_offer = item['offers'].setdefault((account_id, external), {'offer_id': offer.id, 'account_id': account_id, 'external_sku': external, 'available_offer_units': 0, 'unit_factor': factor})
        raw_offer['available_offer_units'] += quantity or 0
        # The WB stock report is one total for all WB warehouses: no regions.
        if raw.get('warehouseId') == 'wb': item['no_regions'] = True
        if account.provider == 'ym': item['no_regions'] = True
        item['available'] = add_known(item['available'], units)
        r = item['regions'].setdefault(region, {'name': region, 'available': 0, 'grade': ''})
        r['available'] = add_known(r['available'], units)
        if grade and (not r['grade'] or grade in DEFICIT): r['grade'] = grade
        c = clusters.setdefault((account.provider, region), {'provider': account.provider, 'name': region, 'available': 0, 'products': set(), 'deficit': set()})
        c['available'] = add_known(c['available'], units)
        if units: c['products'].add(offer.sku_id)
        if grade in DEFICIT: c['deficit'].add(offer.sku_id)
    end = moscow_today()-timedelta(days=1)
    for account_id, external, quantity in db.execute(select(Fact.account_id, Fact.external_sku, func.sum(Fact.quantity)).where(
            Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale', Fact.day > end-timedelta(days=28), Fact.day <= end).group_by(Fact.account_id, Fact.external_sku)):
        offer = offers.get((account_id, external))
        if offer and account_id in accounts and (offer.sku_id, accounts[account_id].provider) in products:
            item = products[offer.sku_id, accounts[account_id].provider]
            factor = confirmed_factor(offer)
            item['unit_factor_confirmed'] &= factor is not None
            item['daily'] = add_known(item['daily'], Decimal((quantity or 0)*factor)/28 if factor is not None else None)
    for (account_id, external), units in seller_schemas(db, tenant, accounts, end).items():
        offer = offers.get((account_id, external))
        item = products.get((offer.sku_id, accounts[account_id].provider)) if offer and account_id in accounts else None
        if item:
            factor = confirmed_factor(offer)
            item['unit_factor_confirmed'] &= factor is not None
            item['own'] = add_known(item['own'], Decimal(units['fbs']*factor)/28 if factor is not None else None)
            item['own_week'] = add_known(item['own_week'], units['fbs_week']*factor if factor is not None else None)
    items = []
    for (sku_id, provider), item in products.items():
        s = skus[sku_id]
        regions = sorted(item['regions'].values(), key=lambda r: (r['available'] is not None, -(r['available'] or 0), r['name']))
        with_stock = [r for r in regions if r['available'] is not None and r['available'] > 0]
        deficit = [r['name'] for r in regions if r['grade'] in DEFICIT and r['available'] == 0]
        top = with_stock[0] if with_stock else None
        share = round(top['available']*100/item['available']) if top and item['available'] else None
        rate = item['daily'] if provider == 'ym' else item['daily']-item['own'] if item['daily'] is not None and item['own'] is not None else None
        complete = item['unit_factor_confirmed'] and not item['stale']
        days = (Decimal(item['available'])/rate).quantize(Decimal('1')) if complete and rate is not None and rate > 0 and item['available'] is not None else None
        if not complete: status = 'unknown'
        elif item['available'] == 0: status = 'own' if item['own_week'] else 'out'
        elif not item.get('no_regions') and (len(with_stock) == 1 or (share or 0) >= 80): status = 'one_region'
        elif deficit: status = 'deficit'
        else: status = 'ok'
        items.append({'id': sku_id, 'code': s.code, 'name': s.name, 'photo_url': photos.get(sku_id), 'provider': provider,
                      'available': item['available'], 'snapshot_on': item['snapshot_on'].isoformat(),
                      'daily': str(item['daily'].quantize(Decimal('.01'))) if item['daily'] is not None else None, 'days': str(days) if days is not None else None,
                      'daily_own': str(item['own'].quantize(Decimal('.01'))) if item['own'] is not None else None, 'own_week': item['own_week'],
                      'regions_with_stock': len(with_stock), 'top_region': top['name'] if top else None, 'top_share': share,
                      'deficit_regions': deficit if complete else [], 'status': status, 'stale': item['stale'],
                      **quality(sku_id, item['unit_factor_confirmed']),
                      **({'quality': 'stale', 'next_action': {'label': 'Обновить остатки', 'href': '/settings/integrations'}} if item['stale'] and item['unit_factor_confirmed'] else {}), 'quantity_complete': complete, 'offers': list(item['offers'].values()),
                      'regions': [{'name': r['name'], 'available': r['available'],
                                   'grade': r['grade'], 'grade_label': GRADES.get(r['grade'], '')} for r in regions]})
    order = {'unknown': -1, 'out': 0, 'own': 1, 'one_region': 2, 'deficit': 3, 'ok': 4, 'idle': 5}
    from ..workspace_v2_models import WorkspaceSignalRule as Rule
    from .workspace_signals import CATALOG
    rule = db.scalar(select(Rule).where(Rule.tenant_id == tenant, Rule.code == 'S2'))
    minimum = {**CATALOG['S2']['config'], **(rule.config if rule else {})}['min_sold']
    for p in items:
        # Out of stock with a few sales a month is not urgent (rule S2 threshold).
        if p['status'] == 'out' and Decimal(p['daily'])*28 < minimum: p['status'] = 'idle'
    items.sort(key=lambda p: (order[p['status']], -Decimal(p['daily']) if p['daily'] is not None else Decimal(0), p['name']))
    linked = {(o.sku_id, accounts[o.account_id].provider) for o in offers.values() if o.sku_id in skus and o.account_id in accounts}
    missing = sorted({PROVIDERS.get(a.provider, a.provider) for a in accounts.values() if not sources[a.id]['rows']})
    known = [item['available'] for item in items if item['available'] is not None]
    return {'as_of': max((item['snapshot_on'] for item in items), default=None),
            'units': sum(known) if known else None,
            'sources': list(sources.values()), 'missing': missing,
            'clusters': sorted(({**c, 'products': len(c['products']), 'deficit': len(c['deficit'])} for c in clusters.values()), key=lambda c: (c['available'] is not None, -(c['available'] or 0), -c['deficit'], c['name'])),
            'products': items, 'unknown_products': len({s for s, p in linked if PROVIDERS.get(p, p) in missing})}
