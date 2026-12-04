"""Tenant-scoped catalog and availability for the internet shop."""
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import floor

from sqlalchemy import and_, case, func, select

from ..catalog_matrix_models import SKUCodeAlias
from ..food_models import FoodSpecification
from ..marketplace_work_models import MarketplaceFact, MarketplaceJob, MarketplaceOffer
from ..models import Audit, SKU, now
from ..shipment_models import ShipmentPlan
from ..site_models import ProductTag, ShopProduct, SiteCategory, SiteProduct, SiteProfile
from ..warehouse_stock_models import FulfillmentDecision, InventoryExpectedMovement, WarehouseStockSnapshot
from ..workspace_models import BundleComponent, ProductLink, Receipt
from ..workspace_v2_models import WorkspaceProductDetail
from . import calc_settings, inventory, onec_stock, shop_profiles, site_api
from .catalog_codes import lookup_key
from .marketplace_work import instant

STATUS_LABELS = shop_profiles.STATUSES
PRICE_LABELS = {'sku': 'Цена из каталога товаров', 'wb': 'Цена продавца на Wildberries',
                'ozon': 'Цена продавца на Ozon', 'ym': 'Цена продавца на Яндекс Маркете', 'none': 'Без цены'}
FEEDS = ('catalog.yml', 'catalog.csv', 'stock.csv')


def latest_time(*values):
    return max((instant(value) for value in values if value is not None), default=None)


def timestamp(value):
    return value.isoformat() if value else None


def updated_since(value):
    if value is None:
        return None
    try:
        return instant(datetime.fromisoformat(value))
    except ValueError:
        raise site_api.SiteError(400, 'invalid_updated_since', 'Укажите дату и время в формате ISO 8601') from None


def settings_changed(db, tenant, *, stock_only=False):
    key = Audit.detail['key'].as_string()
    keys = ('shop.reserve_units', 'shop.reserve_pct', 'shop.zero_when_stale_hours',
            'shop.include_paused', 'shop.feed_cache_minutes', 'sync.onec_stale_hours', 'site.cache_minutes')
    condition = key.in_(keys) if stock_only else key.like('shop.%') | key.in_(
        ('sync.onec_stale_hours', 'site.track_clicks', 'site.cache_minutes'))
    return db.scalar(select(func.max(Audit.created_at)).where(
        Audit.tenant_id == tenant, Audit.action == calc_settings.ACTION, condition))


def cache_stamp(db, tenant, *, stock, catalog, prices):
    models = [SKU, ShopProduct, SKUCodeAlias, BundleComponent, WorkspaceProductDetail, FulfillmentDecision]
    if stock:
        models += [WarehouseStockSnapshot, onec_stock.OnecStockSettings, ProductLink, Receipt,
                   InventoryExpectedMovement, ShipmentPlan]
    if catalog:
        models += [SiteProduct, SiteCategory, SiteProfile, ProductTag, MarketplaceOffer, MarketplaceJob, FoodSpecification]
        if prices:
            models.append(MarketplaceFact)
    # Count also catches removals and rollback to an earlier 1C snapshot.
    columns = []
    for model in models:
        field = model.replaced_at if model is SKUCodeAlias else model.updated_at
        query = select().select_from(model).where(model.tenant_id == tenant)
        if model is MarketplaceFact:
            query = query.where(model.kind == 'prices')
        if model is MarketplaceJob:
            query = query.where(model.kind == 'catalog', model.status == 'done')
        columns.extend(query.with_only_columns(value).scalar_subquery() for value in (func.count(), func.max(field)))
    return (*db.execute(select(*columns)).one(), settings_changed(db, tenant, stock_only=not catalog))


class Assortment:
    def __init__(self, db, tenant):
        self.products = {sku.id: sku for sku in db.scalars(select(SKU).where(SKU.tenant_id == tenant).order_by(SKU.code, SKU.id))}
        self.by_code = {sku.code: sku.id for sku in self.products.values()}
        self.by_normalized_code = {lookup_key(code): identity for code, identity in self.by_code.items()}
        self.by_barcode = {sku.ean: sku.id for sku in self.products.values() if sku.ean}
        self.overrides = {row.sku_id: row for row in db.scalars(select(ShopProduct).where(ShopProduct.tenant_id == tenant))}
        self.aliases = defaultdict(list)
        self.by_alias = {}
        for row in db.scalars(select(SKUCodeAlias).where(SKUCodeAlias.tenant_id == tenant).order_by(
                SKUCodeAlias.replaced_at.desc(), SKUCodeAlias.code)):
            self.aliases[row.sku_id].append(row)
            self.by_alias[lookup_key(row.code)] = row.sku_id
        self.recipes = defaultdict(list)
        self.recipe_changed = {}
        for row in db.scalars(select(BundleComponent).where(BundleComponent.tenant_id == tenant)
                              .order_by(BundleComponent.component_id)):
            self.recipe_changed[row.bundle_id] = latest_time(self.recipe_changed.get(row.bundle_id), row.updated_at)
            if row.component_id in self.products and row.quantity > 0:
                self.recipes[row.bundle_id].append(row)
        for row in db.scalars(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id == tenant,
                              WorkspaceProductDetail.is_bundle.is_(True))):
            self.mark_bundle(row.sku_id, row.updated_at)
        for row in db.scalars(select(FulfillmentDecision).where(FulfillmentDecision.tenant_id == tenant,
                              FulfillmentDecision.kind == 'kit')):
            self.mark_bundle(row.proposal.get('sku_id'), row.updated_at)
        self.bundles = self.recipes.keys() | self.recipe_changed.keys()

    def mark_bundle(self, sku_id, changed_at):
        if sku_id in self.products:
            self.recipe_changed[sku_id] = latest_time(self.recipe_changed.get(sku_id), changed_at)

    def resolve(self, value):
        key = lookup_key(value)
        return self.by_code.get(value) or self.by_normalized_code.get(key) or self.by_alias.get(key) or self.by_barcode.get(key)

    def eligible(self, sku, *, include_components=False):
        override = self.overrides.get(sku.id)
        return (sku.status in STATUS_LABELS and (include_components or not sku.is_component)
                and not (override and override.excluded))

    def changed(self, sku):
        override = self.overrides.get(sku.id)
        return latest_time(sku.updated_at, override.updated_at if override else None,
                           self.recipe_changed.get(sku.id), *(r.replaced_at for r in self.aliases[sku.id]))


def stock_stop_hours(db, tenant, profile):
    stop_hours = calc_settings.get(db, tenant, 'shop.zero_when_stale_hours')
    zero = profile.zero_when_stale if profile is not None else None
    if zero is False:
        stop_hours = 0
    elif zero is True and not stop_hours:
        stop_hours = calc_settings.PARAMETERS['shop.zero_when_stale_hours'].default
    return stop_hours


class Availability:
    def __init__(self, db, tenant, assortment, at, *, detail=False, profile=None):
        self.assortment = assortment
        self.snapshot = onec_stock.latest(db, tenant)
        self.meta = None
        self.deadlines = []
        self.transitions = []
        self.by_id = {}
        self.changed = {}
        if self.snapshot is None:
            return
        snapshot = self.snapshot
        received = instant(snapshot.created_at)
        age_start = min(received, datetime.combine(snapshot.as_of + timedelta(days=1), time.min, tzinfo=onec_stock.MSK))
        stale_hours = calc_settings.get(db, tenant, 'sync.onec_stale_hours')
        stop_hours = stock_stop_hours(db, tenant, profile)
        self.stale = self.threshold(age_start, at, stale_hours)
        self.stopped = stop_hours > 0 and self.threshold(age_start, at, stop_hours)
        warehouse_totals = {} if detail else None
        items = onec_stock.snapshot_items(db, tenant, snapshot)
        _, matched, totals, quantities, _ = onec_stock.totals_by_sku(db, tenant, items, warehouses=warehouse_totals)
        self.meta = dict(as_of=snapshot.as_of.isoformat(), received_at=received.isoformat(),
                         stale=self.stale, articles_unmatched=len(quantities.keys() - matched.keys()))
        config = onec_stock.monitor_settings(db, tenant)
        # Confirmed links and decisions can remap or remove an article from any SKU.
        mapping_changed = [db.scalar(select(func.max(model.updated_at)).where(
            model.tenant_id == tenant, where)) for model, where in (
                (ProductLink, ProductLink.system == 'onec'), (FulfillmentDecision, FulfillmentDecision.kind == 'article'))]
        reconciled = db.scalar(select(func.max(Audit.created_at)).where(
            Audit.tenant_id == tenant, Audit.action == 'warehouse.snapshot_recalculated'))
        stock_changed = latest_time(received, settings_changed(db, tenant, stock_only=True), reconciled,
                                    config.updated_at if config else None, *mapping_changed, *self.transitions)
        shipped = dict((sku_id, (quantity, updated)) for sku_id, quantity, updated in db.execute(select(
            ShipmentPlan.sku_id, func.sum(case((and_(ShipmentPlan.cancelled.is_(False),
                ShipmentPlan.sent_units > 0, onec_stock.shipment_after_snapshot(snapshot)), ShipmentPlan.sent_units), else_=0)),
            func.max(ShipmentPlan.updated_at)).where(ShipmentPlan.tenant_id == tenant).group_by(ShipmentPlan.sku_id)))
        quarantine = defaultdict(int)
        lot_changed = {}
        for sku_id, lot in db.execute(inventory.accounted_lots(tenant)):
            if lot.quarantined:
                quarantine[sku_id] += lot.remaining
            lot_changed[sku_id] = latest_time(lot_changed.get(sku_id), lot.updated_at)
        for sku_id, updated in db.execute(select(InventoryExpectedMovement.sku_id,
                func.max(InventoryExpectedMovement.updated_at)).where(InventoryExpectedMovement.tenant_id == tenant,
                InventoryExpectedMovement.kind == 'receipt').group_by(InventoryExpectedMovement.sku_id)):
            lot_changed[sku_id] = latest_time(lot_changed.get(sku_id), updated)
        reserve_units = calc_settings.get(db, tenant, 'shop.reserve_units')
        reserve_pct = calc_settings.get(db, tenant, 'shop.reserve_pct')
        capacity = {}
        for sku in assortment.products.values():
            on_hand = onec_stock.units(totals.get(sku.id, 0))
            override = assortment.overrides.get(sku.id)
            fixed = override.reserve_units if override and override.reserve_units is not None else reserve_units
            reserve = max(Decimal(fixed), on_hand * reserve_pct / 100)
            sent, shipment_changed = shipped.get(sku.id, (0, None))
            deductions = []
            for reason, qty, label in (
                ('shipped_after_snapshot', sent, 'Отгрузки на площадки, ещё не учтённые в остатках 1С'),
                ('quarantine', quarantine[sku.id], 'Остаток подтверждённых партий в карантине'),
                ('reserve', reserve, 'Резерв для площадок'),
            ):
                if qty > 0:
                    deductions.append(dict(reason=reason, quantity=float(qty), label=label))
            available = max(0, floor(on_hand - sent - quarantine[sku.id] - reserve))
            if self.stopped:
                deductions.append(dict(reason='stale_snapshot', quantity=available,
                                       label=f'Остатки 1С не обновлялись {stop_hours} ч'))
                available = 0
            capacity[sku.id] = available
            if sku.status != 'active':
                deductions.append(dict(reason='not_active', quantity=available, label='Товар не активен'))
                available = 0
            if override and override.max_units is not None:
                available = min(available, override.max_units)
            if profile is not None and profile.max_units is not None:
                available = min(available, profile.max_units)
            row = dict(code=sku.code, uid=sku.id, barcode=sku.ean, quantity=available, on_hand=on_hand,
                       deductions=deductions, as_of=self.meta['as_of'], received_at=self.meta['received_at'], stale=self.stale)
            if detail:
                row['warehouses'] = [dict(name=warehouse, quantity=float(quantity))
                                     for warehouse, quantity in sorted(warehouse_totals.get(sku.id, {}).items())]
            self.by_id[sku.id] = row
            self.changed[sku.id] = latest_time(stock_changed, assortment.changed(sku), shipment_changed, lot_changed.get(sku.id))
        for sku_id in assortment.bundles & self.by_id.keys():
            recipe = assortment.recipes[sku_id]
            self.by_id[sku_id]['assemblable'] = min((capacity[row.component_id] // row.quantity for row in recipe), default=0)
            self.changed[sku_id] = latest_time(self.changed[sku_id], *(self.changed[row.component_id] for row in recipe))

    def threshold(self, age_start, at, hours):
        boundary = age_start + timedelta(hours=hours)
        if boundary > at:
            self.deadlines.append(boundary)
            return False
        self.transitions.append(boundary)
        return True


class Shop:
    def __init__(self, db, tenant, scopes, *, catalog=True, detail=False, feed=False, profile=None):
        self.profile = profile
        self.detail = detail or profile is not None and 'stock_detail' in profile.groups
        self.at = now()
        self.scopes = set(scopes)
        self.assortment = Assortment(db, tenant)
        self.availability = Availability(db, tenant, self.assortment, self.at, detail=self.detail, profile=profile) if 'fulfillment' in scopes else None
        self.source = calc_settings.get(db, tenant, 'shop.price_source')
        self.markup = calc_settings.get(db, tenant, 'shop.price_markup_pct')
        self.include_paused = calc_settings.get(db, tenant, 'shop.include_paused')
        self.changed = settings_changed(db, tenant) if catalog else None
        cache_minutes = calc_settings.get(db, tenant, 'shop.feed_cache_minutes' if feed else 'site.cache_minutes')
        self.deadline = self.at + timedelta(minutes=cache_minutes)
        self.catalog = site_api.Catalog(db, tenant, self.scopes & {'prices'}, private=True, shop=True,
                                        include_components=True, cache_minutes=cache_minutes) if catalog else None
        if catalog and (profile := db.get(SiteProfile, tenant)):
            self.changed = latest_time(self.changed, profile.updated_at)

    def product(self, sku, saved):
        catalog, assortment = self.catalog, self.assortment
        public, _ = catalog.product(sku, saved)
        selected = catalog.selected_cards(sku, saved)
        spec = catalog.specs.get(sku.id)
        recipe = assortment.recipes[sku.id]
        changed = latest_time(assortment.changed(sku), self.changed, saved.updated_at if saved else None,
            spec.updated_at if spec else None, *(r.updated_at for r in catalog.tag_rows[sku.id]),
            *(catalog.category_changed.get(identity) for identity in catalog.product_categories[sku.id]),
            *(offer.updated_at for choices in catalog.offers[sku.id].values() for offer in choices),
            *(catalog.cards.get(site_api.card_key(offer), (None, None, None))[2] for offer in selected.values()),
            *(assortment.changed(assortment.products[r.component_id]) for r in recipe))
        output = {key: public[key] for key in ('code', 'tags', 'description', 'photos', 'weight_g',
                                               'shelf_life', 'composition', 'nutrition', 'facts', 'links')}
        output.update(uid=sku.id, previous_codes=[r.code for r in assortment.aliases[sku.id]],
            barcode=sku.ean, name=public['title'], brand=sku.brand, category=sku.category,
            site_categories=public['categories'], status=sku.status, status_label=STATUS_LABELS[sku.status],
            is_bundle=sku.id in assortment.bundles, components=[
                dict(code=assortment.products[r.component_id].code, uid=r.component_id, quantity=r.quantity) for r in recipe])
        if sku.status == 'paused':
            output['resume_on'] = timestamp(sku.resume_on)
        if 'prices' in self.scopes:
            prices = public.get('prices', [])
            amount = sku.price if self.source == 'sku' else next(
                (r['price'] for r in prices if r['provider'] == self.source), None)
            price = (Decimal(str(amount)) * (1 + self.markup / 100)).quantize(Decimal('1'), rounding=ROUND_HALF_UP) if amount else None
            output.update(price=int(price) if price and price > 0 else None, marketplace_prices=prices)
            observations = [instant(catalog.price_changed[site_api.card_key(offer)])
                            for offer in selected.values() if site_api.card_key(offer) in catalog.price_changed]
            expired = [value + timedelta(days=3) for value in observations if value + timedelta(days=3) <= self.at]
            changed = latest_time(changed, *observations, *expired)
        if self.availability is not None:
            output['fulfillment'] = self.availability.by_id.get(sku.id)
            changed = latest_time(changed, self.availability.changed.get(sku.id))
        output['updated_at'] = timestamp(changed)
        return output

    def selection(self, args, *, feed=False, stock=False):
        if self.profile is not None:
            statuses = set(self.profile.statuses)
        elif stock and not feed or 'code' in args:
            statuses = set(STATUS_LABELS)
        else:
            statuses = {'active', 'paused'} if feed and self.include_paused else {'active'}
        if args.get('status') and args['status'] != 'all':
            statuses = statuses & {args['status']} if self.profile is not None else {args['status']}
        elif args.get('status') == 'all' and self.profile is None:
            statuses = set(STATUS_LABELS)
        components = args.get('include_components')
        if self.profile is not None:
            components = self.profile.include_components and components is not False
        return statuses, bool(components)

    def products(self, args, *, feed=False):
        statuses, components = self.selection(args, feed=feed)
        target = self.assortment.resolve(args['code']) if 'code' in args else None
        since = updated_since(args.get('updated_since'))
        categories = set(self.profile.categories) if self.profile else set()
        q = (args.get('q') or '').casefold()
        category = (args.get('category') or '').casefold()
        rows = []
        for sku, saved in sorted(self.catalog.rows, key=lambda row: (row[0].code, row[0].id)):
            if not self.assortment.eligible(sku, include_components=components):
                continue
            if sku.status not in statuses or ('code' in args and sku.id != target):
                continue
            if (categories and sku.category not in categories) or (category and category != sku.category.casefold()):
                continue
            if q:
                terms = [sku.code, sku.ean or '', *(alias.code for alias in self.assortment.aliases[sku.id])]
                if self.profile is None or 'basic' in self.profile.groups:
                    terms.append(self.catalog.title(sku, saved))
                if not any(q in value.casefold() for value in terms):
                    continue
            row = self.product(sku, saved)
            if since is None or updated_since(row['updated_at']) > since:
                rows.append(row)
        return rows

    def stocks(self, args, *, feed=False):
        codes = args.get('codes')
        if codes is not None:
            values = [code.strip() for code in codes.split(',')]
            if len(values) > 200 or not all(values):
                raise site_api.SiteError(400, 'invalid_codes', 'Укажите до 200 кодов через запятую')
            ids = {self.assortment.resolve(code) for code in values}
        else:
            ids = self.assortment.products.keys()
        since = updated_since(args.get('updated_since'))
        statuses, components = self.selection(args, feed=feed, stock=True)
        categories = set(self.profile.categories) if self.profile else set()
        return [row for sku_id, row in self.availability.by_id.items()
                if sku_id in ids and (sku := self.assortment.products[sku_id]).status in statuses
                and self.assortment.eligible(sku, include_components=components)
                and (not categories or sku.category in categories)
                and (since is None or self.availability.changed[sku_id] > since)]

    def export(self, rows, args, *, stock=False, required=()):
        requested = args.get('fields')
        if self.profile is None and requested is None:
            return rows, None
        root, warehouse = shop_profiles.fieldsets(
            self.scopes, self.profile, stock_only=stock, requested=requested, warehouses=self.detail)
        names = list(root | warehouse) if stock else [*root, *(f'fulfillment.{key}' for key in warehouse)]
        result = []
        for row in rows:
            if stock:
                uid = row['uid']
                values = dict(row, updated_at=timestamp(self.availability.changed[uid]),
                              previous_codes=[alias.code for alias in self.assortment.aliases[uid]])
                result.append({key: values[key] for key in root | warehouse if key in values})
                continue
            projected = {key: row[key] for key in dict.fromkeys((*root, *required)) if key in row}
            if warehouse:
                available = row.get('fulfillment')
                projected['fulfillment'] = ({key: available[key] for key in warehouse if key in available}
                                            if available is not None else None)
            result.append(projected)
        return result, names

    def snapshot(self, fields):
        snapshot = self.availability.meta
        if fields is None:
            return snapshot
        keys = [key for key in ('as_of', 'stale') if key in fields or f'fulfillment.{key}' in fields]
        return (None if snapshot is None else {key: snapshot[key] for key in keys}) if keys else {}

    def expiry(self):
        deadlines = [self.deadline]
        if self.catalog and 'prices' in self.scopes:
            deadlines.append(self.catalog.deadline)
        if self.availability:
            deadlines += self.availability.deadlines
        return min(deadlines)


def response(db, tenant, scopes, route, args, *, profile=None):
    stock = route == 'stock'
    shop = Shop(db, tenant, scopes, catalog=not stock, detail=args.get('detail') == 'warehouses', profile=profile)
    data = shop.stocks(args) if stock else shop.products(args)
    updated = latest_time(*(shop.availability.changed[row['uid']] if stock else updated_since(row['updated_at']) for row in data))
    current, next_cursor = site_api.page(data, args.get('limit', 1), args.get('cursor'))
    current, fields = shop.export(current, args, stock=stock)
    if route == 'item':
        if not current:
            raise site_api.SiteError(404, 'product_not_found', 'Товар не найден или исключён из магазина')
        current = current[0]
    meta = dict(updated_at=timestamp(updated), count=len(current) if isinstance(current, list) else 1, next_cursor=next_cursor)
    if fields is not None:
        meta['fields'] = fields
    if shop.availability is not None and (snapshot := shop.snapshot(fields)) != {}:
        meta['snapshot'] = snapshot
    return dict(data=current, meta=meta), shop.expiry()
