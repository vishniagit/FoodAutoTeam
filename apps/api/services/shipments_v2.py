"""Ozon shipment plan: how many units to ship to each warehouse cluster.

Sales rate per offer comes from loaded sales of the last 28 complete days,
FBO and FBS together: stock placed in Ozon warehouses serves both. Ozon's own
per-cluster average daily sales overstate the volume, so they are used only
to split the rate between clusters. Stock already in a cluster, in transit
to it and in accepted supply requests counts against the need. Quantities
are in marketplace offer units (a set of two is one unit).
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from sqlalchemy import select, func
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from .marketplace_reports import today as moscow_today
from .money_v2 import catalog
from .stock_v2 import seller_schemas, DEFICIT
from .offer_units import confirmed_factor, quality

DAYS = (14, 28, 42)


def plan(db, user, days=28, minimum=5):
    tenant = user['tenant_id']
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == 'ozon'))}
    offers, skus, photos = catalog(db, tenant)
    end = moscow_today()-timedelta(days=1)
    clusters, demand = defaultdict(dict), defaultdict(dict)
    updated = None
    for account_id, external, quantity, raw, at in db.execute(select(Fact.account_id, Fact.external_sku, Fact.quantity, Fact.raw, Fact.updated_at).where(
            Fact.tenant_id == tenant, Fact.kind == 'stocks', Fact.category == 'available_stock_count', Fact.account_id.in_(accounts))):
        raw = raw or {}; name = raw.get('cluster_name') or 'Склад'
        updated = max(updated, at) if updated else at
        c = clusters[account_id, external].setdefault(name, {'available': 0, 'incoming': 0, 'deficit': False})
        c['available'] += quantity or 0
        c['incoming'] += (raw.get('transit_stock_count') or 0)+(raw.get('requested_stock_count') or 0)
        c['deficit'] |= raw.get('turnover_grade_cluster') in DEFICIT
        # The cluster rate repeats on every warehouse row of the cluster.
        demand[account_id, external][name] = max(demand[account_id, external].get(name, 0), raw.get('ads_cluster') or 0)
    sold = {(a, s): q or 0 for a, s, q in db.execute(select(Fact.account_id, Fact.external_sku, func.sum(Fact.quantity)).where(
        Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale', Fact.account_id.in_(accounts),
        Fact.day > end-timedelta(days=28), Fact.day <= end).group_by(Fact.account_id, Fact.external_sku))}
    schemas = seller_schemas(db, tenant, accounts, end)
    overall = defaultdict(float)
    for rates in demand.values():
        for name, rate in rates.items(): overall[name] += rate
    items, totals = [], defaultdict(lambda: {'units': 0, 'products': 0})
    for key, units in sold.items():
        offer = offers.get(key)
        if not units or not offer or offer.sku_id not in skus: continue
        factor = confirmed_factor(offer)
        daily = Decimal(units)/28
        rates = demand.get(key) or {}
        weights = rates if sum(rates.values()) else overall
        total = sum(weights.values())
        if not total: continue
        lines = []
        for name in sorted(set(weights) | set(clusters.get(key, {}))):
            share = Decimal(str(weights.get(name, 0)/total))
            stock = clusters.get(key, {}).get(name, {'available': 0, 'incoming': 0, 'deficit': False})
            if not share and not stock['available']: continue
            cluster_daily = daily*share
            need = int((cluster_daily*days-stock['available']-stock['incoming']).to_integral_value(ROUND_CEILING))
            lines.append({'cluster': name, 'share': round(float(share)*100, 1), 'daily': str(cluster_daily.quantize(Decimal('.01'))),
                          'available': stock['available'], 'incoming': stock['incoming'], 'deficit': stock['deficit'],
                          'days': str((stock['available']/cluster_daily).quantize(Decimal('1'))) if cluster_daily and factor is not None else None,
                          'ship': (need if need >= minimum else 0) if factor is not None else None})
        lines.sort(key=lambda l: (-(l['ship'] or 0), -l['share'], l['cluster']))
        ship = sum(l['ship'] for l in lines) if factor is not None else None
        for l in lines:
            if l['ship']: totals[l['cluster']]['units'] += l['ship']; totals[l['cluster']]['products'] += 1
        sku = skus[offer.sku_id]; split = schemas.get(key, {'fbs': 0})
        items.append({'id': offer.sku_id, 'external_sku': key[1], 'article': offer.article, 'name': sku.name, 'offer_name': offer.name,
                      'code': sku.code, 'photo_url': photos.get(offer.sku_id), 'unit_factor': factor, **quality(offer.sku_id, factor is not None), 'units_basis': 'marketplace_offer_units',
                      'daily': str(daily.quantize(Decimal('.01'))), 'own_share': round(split['fbs']*100/units) if units else 0,
                      'available': sum(l['available'] for l in lines), 'incoming': sum(l['incoming'] for l in lines),
                      'estimated': not sum(rates.values()), 'ship': ship, 'clusters': lines})
    items.sort(key=lambda i: (-(i['ship'] or 0), -Decimal(i['daily']), i['name']))
    return {'days': days, 'minimum': minimum, 'choices': list(DAYS), 'until': str(end), 'updated_at': updated,
            'clusters': sorted(({'name': n, **v} for n, v in totals.items()), key=lambda c: (-c['units'], c['name'])),
            'items': items, 'connected': bool(accounts), 'units_basis': 'marketplace_offer_units', 'quantity_complete': all(i['unit_factor_confirmed'] for i in items)}
