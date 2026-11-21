"""One freshness and unit convention for decisions over the entire assortment."""
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from sqlalchemy import select, func
from collections import defaultdict
from ..models import SKU, now
from ..workspace_models import ProductPolicy, Supplier, PurchaseOrder, Receipt
from ..supplier_sku_models import SupplierSKUCondition
from ..autopilot_models import AutopilotEconomics, AutopilotPolicy
from ..autopilot_schemas import Settings
from ..food_models import FoodSpecification
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceStream as Stream
from .marketplace_work import coverage, instant, digest
from .marketplace_data_policy import business_day
from .offer_units import confirmed_factor
from . import price_economics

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


def load_page(db, tenant, skus, accounts, settings, at):
    """Request-local facts only; SQL count is bounded by settings/providers.

    The single-offer execution path still re-reads its source. Nothing from a
    previous request or another tenant is reused to authorize an action.
    """
    ids, account_ids = [s.id for s in skus], [a.id for a in accounts]
    page = {'offers': defaultdict(list), 'facts': defaultdict(list), 'streams': defaultdict(dict),
            'jobs': defaultdict(list), 'economics': {}, 'thresholds': {}, 'food': {},
            'supplier': {}, 'vendor': {}, 'incoming': defaultdict(int), 'lots': defaultdict(list), 'sold': {}}
    if not ids or not account_ids:
        return page
    for offer in db.scalars(select(Offer).where(Offer.tenant_id == tenant,
            Offer.sku_id.in_(ids), Offer.account_id.in_(account_ids))):
        page['offers'][offer.sku_id, offer.account_id].append(offer)
    for stream in db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.account_id.in_(account_ids))):
        page['streams'][stream.account_id][stream.kind] = stream
    day = business_day(at)
    end = day-timedelta(days=1)
    histories = {item.history_days for item in settings}
    start = day-timedelta(days=max(histories))
    for job in db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id.in_(account_ids),
            Job.kind == 'sales', Job.status == 'done', Job.since <= end, Job.until >= start)):
        page['jobs'][job.account_id].append(job)
    for model, key in ((AutopilotEconomics, 'economics'), (ProductPolicy, 'thresholds'), (FoodSpecification, 'food')):
        for row in db.scalars(select(model).where(model.tenant_id == tenant, model.sku_id.in_(ids))):
            page[key][(row.sku_id, row.provider) if key == 'economics' else row.sku_id] = row
    for condition in db.scalars(select(SupplierSKUCondition).where(SupplierSKUCondition.tenant_id == tenant,
            SupplierSKUCondition.sku_id.in_(ids), SupplierSKUCondition.state == 'active', SupplierSKUCondition.assignment == 'primary')):
        page['supplier'].setdefault(condition.sku_id, condition)
    vendors = [row.supplier_id for row in page['supplier'].values()]
    if vendors:
        page['vendor'] = {r.id: r for r in db.scalars(select(Supplier).where(Supplier.tenant_id == tenant, Supplier.id.in_(vendors)))}
    received = defaultdict(int)
    for receipt, sku_id in db.execute(select(Receipt, PurchaseOrder.sku_id).join(PurchaseOrder,
            (PurchaseOrder.id == Receipt.order_id) & (PurchaseOrder.tenant_id == Receipt.tenant_id)).where(
            Receipt.tenant_id == tenant, PurchaseOrder.sku_id.in_(ids))):
        received[receipt.order_id] += receipt.received
        if receipt.remaining > 0:
            page['lots'][sku_id].append(receipt)
    for order in db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant,
            PurchaseOrder.sku_id.in_(ids), PurchaseOrder.status.in_(('approved', 'ordered', 'in_transit')))):
        page['incoming'][order.sku_id] += max(0, order.quantity-received[order.id])
    # Join the offers on all scope fields; no unrelated seller facts are loaded.
    offer_scope = (Offer.tenant_id == Fact.tenant_id) & (Offer.account_id == Fact.account_id) & (Offer.external_sku == Fact.external_sku)
    base = (Fact.tenant_id == tenant, Offer.sku_id.in_(ids), Fact.account_id.in_(account_ids))
    # An external offer is unique per account, so this join cannot multiply it.
    for fact in db.scalars(select(Fact).join(Offer, offer_scope).where(*base, Fact.kind.in_(('stocks', 'prices')))):
        page['facts'][fact.account_id, fact.external_sku].append(fact)
    for provider in {account.provider for account in accounts}:
        provider_ids = [a.id for a in accounts if a.provider == provider]
        fulfilment = Fact.raw['warehouseType'].as_string().in_(('Склад WB', 'Склад ВБ')) if provider == 'wb' else func.lower(Fact.raw['posting']['delivery_schema'].as_string()) == 'fbo'
        for history in histories:
            for account_id, external, sold in db.execute(select(Fact.account_id, Fact.external_sku,
                    func.sum(Fact.quantity)).join(Offer, offer_scope).where(*base,
                    Fact.account_id.in_(provider_ids), Fact.kind == 'sales', Fact.category == 'sale',
                    Fact.day >= day-timedelta(days=history), Fact.day <= end, fulfilment).group_by(Fact.account_id, Fact.external_sku)):
                page['sold'][history, account_id, external] = sold
    return page


def offer_state(db, tenant, sku, account, offer, settings, at=None, *, page=None, margin_context=None):
    at = at or now()
    day = business_day(at)
    start, end = day - timedelta(days=settings.history_days), day - timedelta(days=1)
    reasons = []
    if sku.status != 'active':
        reasons.append('sku_not_active')
    if confirmed_factor(offer) is None or not offer.packaging:
        reasons.append('mapping_unconfirmed')
    streams = page['streams'][account.id] if page is not None else {r.kind: r for r in db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.account_id == account.id))}
    for kind, minutes in (('stocks', settings.fresh_minutes), ('prices', settings.fresh_minutes), ('catalog', 1440)):
        stream = streams.get(kind)
        if not stream or not stream.last_success_at or instant(stream.last_success_at) < instant(at) - timedelta(minutes=minutes):
            reasons.append(kind + '_stale')
    jobs = [j for j in page['jobs'][account.id] if j.since <= end and j.until >= start] if page is not None else list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account.id,
        Job.kind == 'sales', Job.status == 'done', Job.since <= end, Job.until >= start)))
    if not coverage(jobs, start, end):
        reasons.append('sales_history_incomplete')
    rates = None
    economic_reasons = []
    if margin_context is not None:
        rates = price_economics.resolve_rates(margin_context, sku, account.provider)
        economics = None
        if rates.reason:
            economic_reasons.append(rates.reason)
    else:
        economics = page['economics'].get((sku.id, account.provider)) if page is not None else db.scalar(select(
            AutopilotEconomics).where(AutopilotEconomics.tenant_id == tenant, AutopilotEconomics.sku_id == sku.id,
                                     AutopilotEconomics.provider == account.provider))
        economics = economics_data(economics)
        if not economics or not economics['confirmed_by']:
            economic_reasons.append('economics_unconfirmed')
        elif not economics['valid_from'] <= str(day) <= economics['valid_until']:
            economic_reasons.append('economics_expired')
    thresholds = page['thresholds'].get(sku.id) if page is not None else db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant, ProductPolicy.sku_id == sku.id))
    food = page['food'].get(sku.id) if page is not None else db.scalar(select(FoodSpecification).where(FoodSpecification.tenant_id == tenant, FoodSpecification.sku_id == sku.id))
    shelf_days = min(thresholds.shelf_life_days, food.shelf_life_days) if thresholds and food and food.shelf_life_days else None
    factor = confirmed_factor(offer)
    external = offer.external_sku if offer else ''
    facts = page['facts'][account.id, external] if page is not None and offer else list(db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.account_id == account.id,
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
    sold = page['sold'].get((settings.history_days, account.id, external), 0) if page is not None and offer else db.scalar(select(func.coalesce(func.sum(Fact.quantity), 0)).where(Fact.tenant_id == tenant,
        Fact.account_id == account.id, Fact.external_sku == external, Fact.kind == 'sales', Fact.category == 'sale',
        Fact.day >= start, Fact.day <= end, fulfilment)) if offer else 0
    daily = Decimal(sold or 0) / settings.history_days
    supplier = page['supplier'].get(sku.id) if page is not None else db.scalar(select(SupplierSKUCondition).where(SupplierSKUCondition.tenant_id == tenant,
        SupplierSKUCondition.sku_id == sku.id, SupplierSKUCondition.state == 'active', SupplierSKUCondition.assignment == 'primary'))
    vendor = page['vendor'].get(supplier.supplier_id) if page is not None and supplier else db.scalar(select(Supplier).where(Supplier.tenant_id == tenant, Supplier.id == supplier.supplier_id)) if supplier else None
    supplier_valid = bool(supplier and vendor and vendor.status not in ('blocked', 'found') and
        supplier.sku_version == sku.version and supplier.supplier_version == vendor.version and
        supplier.effective_on <= day and supplier.lead_days is not None and supplier.moq and supplier.pack_units)
    if page is None:
        incoming = 0
        for order in db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant,
            PurchaseOrder.sku_id == sku.id, PurchaseOrder.status.in_(('approved', 'ordered', 'in_transit')))):
            received = db.scalar(select(func.coalesce(func.sum(Receipt.received), 0)).where(Receipt.tenant_id == tenant, Receipt.order_id == order.id))
            incoming += max(0, order.quantity - received)
        from .inventory import stock_summary
        own_stock = stock_summary(db, tenant, sku, today=day)
    else:
        incoming = page['incoming'][sku.id]
        from .inventory import summarize_lots
        own_stock = summarize_lots(sku, page['lots'][sku.id], day)
    minimum = None
    target_margin = max(settings.min_margin_pct, thresholds.min_margin_pct) if thresholds else settings.min_margin_pct
    if factor and not economic_reasons:
        if rates is not None:
            issue, cents = price_economics.margin_price(price_economics.resolved_inputs(rates, factor=factor), target_margin)
            if issue:
                economic_reasons.append(price_economics.REASONS[issue])
            else:
                minimum = Decimal(cents) / 100
        elif economics:
            minimum = minimum_price(economics, factor, target_margin)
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
    if rates is not None:
        snapshot.update(economics_source=rates.source.model_dump(mode='json') if rates.source else None,
                        economics_token=rates.freeze_token, economics_reason=rates.reason)
    return {'sku_id': sku.id, 'name': sku.name, 'code': sku.code, 'provider': account.provider,
        'account_id': account.id, 'external_sku': external, 'economics': economics,
        'stock': stock, 'daily': str(daily.quantize(Decimal('.000001'))), 'current_price': str(current) if current is not None else None,
        'minimum_price': str(minimum) if minimum is not None else None,
        'price_reasons': sorted(set(price_reasons)), 'supply_reasons': sorted(set(supply_reasons)),
        'snapshot': snapshot, 'source_hash': digest(snapshot)}


def report(db, tenant, offset=0, limit=25, provider=None):
    query = select(SKU).where(SKU.tenant_id == tenant, SKU.status.not_in(('paused', 'archived')))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    skus = list(db.scalars(query.order_by(SKU.code, SKU.id).offset(offset).limit(limit)))
    accounts = list(db.scalars(select(Account).where(Account.tenant_id == tenant)))
    if provider:
        accounts = [a for a in accounts if a.provider == provider]
    items = []
    policies = {(p.kind, p.provider): Settings.model_validate(p.settings) for p in db.scalars(select(AutopilotPolicy)
        .where(AutopilotPolicy.tenant_id == tenant, AutopilotPolicy.kind.in_(('price', 'purchase'))))}
    at = now()
    page = load_page(db, tenant, skus, accounts, [Settings(), *policies.values()], at)
    for sku in skus:
        for account in accounts:
            offers = page['offers'][sku.id, account.id]
            for offer in offers or [None]:
                price_settings = policies.get(('price', account.provider), Settings())
                supply_settings = policies.get(('purchase', account.provider), Settings())
                row = offer_state(db, tenant, sku, account, offer, price_settings, at, page=page)
                if supply_settings != price_settings:
                    row['supply_reasons'] = offer_state(db, tenant, sku, account, offer, supply_settings, at, page=page)['supply_reasons']
                row.pop('snapshot')
                items.append(row)
        if not accounts:
            items.append({'sku_id': sku.id, 'name': sku.name, 'code': sku.code, 'provider': provider or '',
                          'price_reasons': ['account_missing'], 'supply_reasons': ['account_missing']})
    return {'items': items, 'pagination': {'offset': offset, 'limit': limit, 'total': total, 'has_more': offset + limit < total},
            'as_of': now().isoformat(), 'summary_scope': 'current_page'}
