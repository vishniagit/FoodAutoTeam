"""One freshness and unit convention for decisions over the entire assortment."""
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from sqlalchemy import select, func
from ..models import SKU, now
from ..workspace_models import ProductPolicy, Supplier, PurchaseOrder, Receipt
from ..supplier_sku_models import SupplierSKUCondition
from ..autopilot_models import AutopilotEconomics, AutopilotPolicy
from ..autopilot_schemas import Settings
from ..food_models import FoodSpecification
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceStream as Stream
from .marketplace_work import coverage, instant, digest
from .marketplace_data_policy import business_day

MONEY_FIELDS = ('unit_cost', 'logistics', 'storage', 'fees_pct', 'ads_pct', 'returns_pct', 'tax_pct')


def economics_data(row):
    if row is None:
        return None
    return {'version': row.version, **{key: str(getattr(row, key)) for key in MONEY_FIELDS},
            'valid_from': str(row.valid_from), 'valid_until': str(row.valid_until),
            'source_ref': row.source_ref, 'confirmed_by': row.confirmed_by}


def minimum_price(economics, factor, margin):
    rate = sum((Decimal(economics[key]) for key in ('fees_pct', 'ads_pct', 'returns_pct', 'tax_pct')), Decimal(0))
    denominator = 1 - (rate + Decimal(margin)) / 100
    if denominator <= 0:
        return None
    fixed = Decimal(economics['unit_cost']) * factor + Decimal(economics['logistics']) + Decimal(economics['storage'])
    return (fixed / denominator).quantize(Decimal('.01'), rounding=ROUND_CEILING)


def offer_state(db, tenant, sku, account, offer, settings, at=None):
    at = at or now()
    day = business_day(at)
    start, end = day - timedelta(days=settings.history_days), day - timedelta(days=1)
    reasons = []
    if sku.status != 'active':
        reasons.append('sku_not_active')
    if not offer or not offer.confirmed_by or not offer.unit_factor or not offer.packaging:
        reasons.append('mapping_unconfirmed')
    streams = {r.kind: r for r in db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.account_id == account.id))}
    for kind, minutes in (('stocks', settings.fresh_minutes), ('prices', settings.fresh_minutes), ('catalog', 1440)):
        stream = streams.get(kind)
        if not stream or not stream.last_success_at or instant(stream.last_success_at) < instant(at) - timedelta(minutes=minutes):
            reasons.append(kind + '_stale')
    jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account.id,
        Job.kind == 'sales', Job.status == 'done', Job.since <= end, Job.until >= start)))
    if not coverage(jobs, start, end):
        reasons.append('sales_history_incomplete')
    economics = db.scalar(select(AutopilotEconomics).where(AutopilotEconomics.tenant_id == tenant,
        AutopilotEconomics.sku_id == sku.id, AutopilotEconomics.provider == account.provider))
    economics = economics_data(economics)
    economic_reasons = []
    if not economics or not economics['confirmed_by']:
        economic_reasons.append('economics_unconfirmed')
    elif not economics['valid_from'] <= str(day) <= economics['valid_until']:
        economic_reasons.append('economics_expired')
    thresholds = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant, ProductPolicy.sku_id == sku.id))
    food = db.scalar(select(FoodSpecification).where(FoodSpecification.tenant_id == tenant, FoodSpecification.sku_id == sku.id))
    shelf_days = min(thresholds.shelf_life_days, food.shelf_life_days) if thresholds and food and food.shelf_life_days else None
    factor = offer.unit_factor if offer and offer.unit_factor else None
    external = offer.external_sku if offer else ''
    facts = list(db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.account_id == account.id,
        Fact.external_sku == external, Fact.kind.in_(('stocks', 'prices'))))) if offer else []
    price_facts = [f for f in facts if f.kind == 'prices' and f.amount is not None]
    price_fact = max(price_facts, key=lambda f: instant(f.updated_at)) if price_facts else None
    current = price_fact.amount if price_fact else None
    stock_facts = [f for f in facts if f.kind == 'stocks' and f.category in ('quantity', 'available_stock_count')]
    stock = sum((f.quantity or 0 for f in stock_facts), 0) if stock_facts else None
    if stock is None:
        reasons.append('stock_unknown')
    # A successful snapshot alone cannot make an old individual row current.
    if any(instant(f.updated_at) < instant(at) - timedelta(minutes=settings.fresh_minutes) for f in stock_facts):
        if 'stocks_stale' not in reasons:
            reasons.append('stocks_stale')
    if not price_fact or current <= 0:
        economic_reasons.append('price_unknown')
    elif instant(price_fact.updated_at) < instant(at) - timedelta(minutes=settings.fresh_minutes):
        if 'prices_stale' not in reasons:
            reasons.append('prices_stale')
    fulfilment = Fact.raw['warehouseType'].as_string().in_(('Склад WB', 'Склад ВБ')) if account.provider == 'wb' else func.lower(Fact.raw['posting']['delivery_schema'].as_string()) == 'fbo'
    sold = db.scalar(select(func.coalesce(func.sum(Fact.quantity), 0)).where(Fact.tenant_id == tenant,
        Fact.account_id == account.id, Fact.external_sku == external, Fact.kind == 'sales', Fact.category == 'sale',
        Fact.day >= start, Fact.day <= end, fulfilment)) if offer else 0
    daily = Decimal(sold or 0) / settings.history_days
    supplier = db.scalar(select(SupplierSKUCondition).where(SupplierSKUCondition.tenant_id == tenant,
        SupplierSKUCondition.sku_id == sku.id, SupplierSKUCondition.state == 'active', SupplierSKUCondition.assignment == 'primary'))
    vendor = db.scalar(select(Supplier).where(Supplier.tenant_id == tenant, Supplier.id == supplier.supplier_id)) if supplier else None
    supplier_valid = bool(supplier and vendor and vendor.status not in ('blocked', 'found') and
        supplier.sku_version == sku.version and supplier.supplier_version == vendor.version and
        supplier.effective_on <= day and supplier.lead_days is not None and supplier.moq and supplier.pack_units)
    incoming = 0
    for order in db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant,
        PurchaseOrder.sku_id == sku.id, PurchaseOrder.status.in_(('approved', 'ordered', 'in_transit')))):
        received = db.scalar(select(func.coalesce(func.sum(Receipt.received), 0)).where(Receipt.tenant_id == tenant, Receipt.order_id == order.id))
        incoming += max(0, order.quantity - received)
    from .inventory import stock_summary
    own_stock = stock_summary(db, tenant, sku, today=day)
    minimum = minimum_price(economics, factor, max(settings.min_margin_pct, thresholds.min_margin_pct) if thresholds else settings.min_margin_pct) if economics and factor and not economic_reasons else None
    price_reasons = reasons + economic_reasons
    if thresholds is None:
        price_reasons.append('price_limits_missing')
    elif minimum is None or minimum > thresholds.price_ceiling * (factor or 1) or thresholds.price_floor <= 0:
        price_reasons.append('margin_outside_limits')
    supply_reasons = [r for r in reasons if r not in ('prices_stale',)]
    if not supplier_valid:
        supply_reasons.append('supplier_terms_unconfirmed')
    if not daily:
        supply_reasons.append('demand_unknown')
    if not own_stock['consistent']:
        supply_reasons.append('inventory_unreconciled')
    if not food or not food.facts_confirmed or not food.shelf_life_days:
        supply_reasons.append('food_facts_unconfirmed')
    if shelf_days is None or shelf_days < settings.min_shelf_days:
        supply_reasons.append('shelf_life_insufficient')
    snapshot = {'sku_id': sku.id, 'sku_version': sku.version, 'sku_status': sku.status,
        'account_id': account.id, 'account_key': account.account_key, 'provider': account.provider,
        'offer_id': offer.id if offer else None, 'offer_version': offer.version if offer else None,
        'external_sku': external, 'unit_factor': factor, 'economics': economics,
        'thresholds': {k: str(getattr(thresholds, k) * (factor or 1) if k in ('price_floor', 'price_ceiling') else shelf_days if k == 'shelf_life_days' and shelf_days is not None else getattr(thresholds, k))
                       for k in ('price_floor', 'price_ceiling', 'min_margin_pct', 'max_price_step_pct', 'shelf_life_days')} if thresholds else None,
        'price_limits_basis': 'internal_unit_converted_to_marketplace_pack',
        'food_version': food.version if food else None,
        'facts': sorted([[f.id, f.revision, f.payload_hash] for f in facts]),
        'sales': {'since': str(start), 'until': str(end), 'units': sold or 0, 'fulfilment': 'fbw_fbo'},
        'supplier': {'id': supplier.id, 'version': supplier.version, 'supplier_id': supplier.supplier_id,
                     'supplier_version': supplier.supplier_version, 'lead_days': supplier.lead_days,
                     'moq': supplier.moq, 'pack_units': supplier.pack_units} if supplier else None,
        'incoming_internal_units': incoming or 0, 'own_available_internal_units': own_stock['available']}
    return {'sku_id': sku.id, 'name': sku.name, 'code': sku.code, 'provider': account.provider,
        'account_id': account.id, 'external_sku': external, 'economics': economics,
        'stock': stock, 'daily': str(daily.quantize(Decimal('.000001'))), 'current_price': str(current) if current is not None else None,
        'minimum_price': str(minimum) if minimum is not None else None,
        'price_reasons': sorted(set(price_reasons)), 'supply_reasons': sorted(set(supply_reasons)),
        'snapshot': snapshot, 'source_hash': digest(snapshot)}


def report(db, tenant, offset=0, limit=25, provider=None):
    query = select(SKU).where(SKU.tenant_id == tenant, SKU.status != 'archived')
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    skus = list(db.scalars(query.order_by(SKU.code, SKU.id).offset(offset).limit(limit)))
    accounts = list(db.scalars(select(Account).where(Account.tenant_id == tenant)))
    if provider:
        accounts = [a for a in accounts if a.provider == provider]
    items = []
    policies = {(p.kind, p.provider): Settings.model_validate(p.settings) for p in db.scalars(select(AutopilotPolicy)
        .where(AutopilotPolicy.tenant_id == tenant, AutopilotPolicy.kind.in_(('price', 'purchase'))))}
    for sku in skus:
        for account in accounts:
            offers = list(db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.account_id == account.id, Offer.sku_id == sku.id)))
            for offer in offers or [None]:
                price_settings = policies.get(('price', account.provider), Settings())
                supply_settings = policies.get(('purchase', account.provider), Settings())
                row = offer_state(db, tenant, sku, account, offer, price_settings)
                if supply_settings != price_settings:
                    row['supply_reasons'] = offer_state(db, tenant, sku, account, offer, supply_settings)['supply_reasons']
                row.pop('snapshot')
                items.append(row)
        if not accounts:
            items.append({'sku_id': sku.id, 'name': sku.name, 'code': sku.code, 'provider': provider or '',
                          'price_reasons': ['account_missing'], 'supply_reasons': ['account_missing']})
    return {'items': items, 'pagination': {'offset': offset, 'limit': limit, 'total': total, 'has_more': offset + limit < total},
            'as_of': now().isoformat(), 'summary_scope': 'current_page'}
