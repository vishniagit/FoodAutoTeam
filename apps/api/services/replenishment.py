"""Replenishment evidence: own stock, dated incoming orders and procurement cash.

Quantities are catalog units. Marketplace stocks stay separate; only the own
warehouse is a common pool. A late supplier order never covers a future gap.
No operation here moves stock, confirms a payment or changes a product cost.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
import hashlib
import json

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import load_only

from ..models import SKU
from ..order_payment_models import OrderPaymentPlan
from ..shipment_models import ShipmentPlan
from ..warehouse_stock_models import WarehouseStockSnapshot
from ..workspace_models import PurchaseOrder, Quote, Receipt, SalesDay, BundleComponent
from . import calc_settings, inventory, order_payments
from .marketplace_reports import today
from .marketplace_work import instant
from .marketplace_data_policy import business_day
from .procurement_reads import costs
from .supplier_quote_page import quote_totals

CENT = Decimal('.01')
MAX_ROWS = 10000


def is_kit(db, tenant, sku_id):
    from ..workspace_v2_models import WorkspaceProductDetail
    from ..warehouse_stock_models import FulfillmentDecision
    return bool(db.scalar(select(WorkspaceProductDetail.is_bundle).where(
        WorkspaceProductDetail.tenant_id == tenant, WorkspaceProductDetail.sku_id == sku_id))
        or db.scalar(select(BundleComponent.id).where(BundleComponent.tenant_id == tenant,
            BundleComponent.bundle_id == sku_id).limit(1))
        or db.scalar(select(FulfillmentDecision.id).where(FulfillmentDecision.tenant_id == tenant,
            FulfillmentDecision.kind == 'kit', FulfillmentDecision.proposal['sku_id'].as_string() == sku_id).limit(1)))


def explode_bundles(db, user, products, evidence_by_sku=None):
    """Project ready kit stock and demand onto leaf components, once per kit."""
    from copy import deepcopy
    from ..workspace_v2_models import WorkspaceProductDetail
    result = deepcopy(products)
    by_id = {p['id']: p for p in result}
    flagged = set(db.scalars(select(WorkspaceProductDetail.sku_id).where(
        WorkspaceProductDetail.tenant_id == user['tenant_id'], WorkspaceProductDetail.is_bundle.is_(True))))
    graph = defaultdict(list)
    for row in db.scalars(select(BundleComponent).where(BundleComponent.tenant_id == user['tenant_id'])):
        graph[row.bundle_id].append((row.component_id, row.quantity))
    def leaves(identity, path):
        if identity in path:
            raise ValueError('Цикл в составе набора: проверьте комплектацию')
        if identity not in graph:
            if identity in flagged:
                raise ValueError('Не заполнен состав набора')
            return [(identity, 1)]
        found = []
        for child, count in graph[identity]:
            if count <= 0:
                raise ValueError('Некорректное количество в составе набора')
            found.extend((sid, units*count) for sid, units in leaves(child, path | {identity}))
        return found
    for product in products:
        if product['id'] not in flagged and product['id'] not in graph:
            continue
        kit = by_id[product['id']]
        kit['is_bundle'] = True
        try:
            composition = leaves(kit['id'], set())
        except ValueError as error:
            kit['bundle_error'] = str(error)
            continue
        # Sum duplicate leaf components reached through different sub-kits.
        quantities = defaultdict(int)
        for sid, count in composition:
            quantities[sid] += count
        for sid, count in quantities.items():
            if sid not in by_id:
                kit['bundle_error'] = 'Составляющая набора недоступна в активном ассортименте'
                continue
            target = by_id[sid]
            channels = target.setdefault('account_channels', deepcopy(target['channels']))
            for key, source in (product.get('account_channels') or product['channels']).items():
                channel = deepcopy(source)
                channel['units'] = source['units']*count if source.get('units') is not None else None
                channel['stock'] = source['stock']*count if source.get('stock') is not None else None
                channel['provider'] = source.get('provider', key)
                channel['bundle_id'] = kit['id']
                channel['bundle_name'] = kit['name']
                kit_evidence = (evidence_by_sku or {}).get(kit['id'], {})
                channel['bundle_available'] = kit_evidence.get('own', {}).get('free', 0)*count
                if 'stock_days' in kit_evidence:
                    provider = source.get('provider', key).lower()
                    channel['in_stock_days'] = kit_evidence['stock_days'].get(provider+':'+source.get('account_id', key),
                        kit_evidence['stock_days'].get(provider+':'+source.get('account', '')))
                # Kit shipment reserves must not be credited to component stock.
                channel['bundle_component'] = True
                channels['bundle:'+kit['id']+':'+key] = channel
            target['unit_factor_confirmed'] = (target.get('unit_factor_confirmed', True) if target.get('channels') else True) and product.get('unit_factor_confirmed', True)
    return result


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode()).hexdigest()


def bounded(db, statement):
    rows = list(db.scalars(statement.limit(MAX_ROWS + 1)))
    if len(rows) > MAX_ROWS:
        raise HTTPException(409, 'Слишком много оснований пополнения; сузьте ассортимент')
    return rows


def context(db, user):
    tenant, day = user['tenant_id'], today()
    velocity_days = calc_settings.get(db, tenant, 'supply.velocity_days')
    default_safety = calc_settings.get(db, tenant, 'supply.safety_days')
    default_lead = calc_settings.get(db, tenant, 'supply.lead_days')
    skus = bounded(db, select(SKU).options(load_only(SKU.id, SKU.stock, SKU.version, raiseload=True)).where(SKU.tenant_id == tenant, SKU.status == 'active'))
    ids = [s.id for s in skus]
    order_fields = ('id','tenant_id','sku_id','supplier_id','status','quantity','expected_on','version')
    orders = bounded(db, select(PurchaseOrder).options(load_only(*(getattr(PurchaseOrder,k) for k in order_fields),raiseload=True))
        .where(PurchaseOrder.tenant_id == tenant, PurchaseOrder.sku_id.in_(ids), PurchaseOrder.status.in_(['draft','approved','in_transit']))) if ids else []
    by_order = {o.id: o for o in orders}
    lot_rows = list(db.execute(select(Receipt, PurchaseOrder.sku_id).join(PurchaseOrder,
        (PurchaseOrder.id == Receipt.order_id) & (PurchaseOrder.tenant_id == Receipt.tenant_id)).where(
        Receipt.tenant_id == tenant, PurchaseOrder.sku_id.in_(ids), Receipt.remaining > 0).limit(MAX_ROWS+1))) if ids else []
    if len(lot_rows) > MAX_ROWS:
        raise HTTPException(409, 'Слишком много активных партий; сузьте ассортимент')
    shipments = bounded(db, select(ShipmentPlan).where(ShipmentPlan.tenant_id == tenant, ShipmentPlan.sku_id.in_(ids),
        ShipmentPlan.cancelled.is_(False), or_(ShipmentPlan.accepted_final.is_(False),ShipmentPlan.sent_units>0))) if ids else []
    received = dict(db.execute(select(Receipt.order_id, func.sum(Receipt.received)).where(Receipt.tenant_id == tenant,
        Receipt.order_id.in_(by_order)).group_by(Receipt.order_id)).all()) if by_order else {}
    pending_rows = inventory.pending(db, tenant)
    protected = {m.reference for m in pending_rows if m.kind == 'receipt'}
    history = list(db.execute(select(SalesDay.sku_id, SalesDay.channel, SalesDay.account,
        func.count(func.distinct(SalesDay.day))).where(SalesDay.tenant_id == tenant,
        SalesDay.sku_id.in_(ids), SalesDay.day > day-timedelta(days=velocity_days), SalesDay.day <= day,
        SalesDay.stock > 0).group_by(SalesDay.sku_id, SalesDay.channel, SalesDay.account))) if ids else []
    stock_days = defaultdict(dict)
    for sid, channel, account, days in history:
        stock_days[sid][channel.lower()+':'+account] = days
    lots, by_sku, reserved, shipment_details = defaultdict(list), defaultdict(list), defaultdict(int), defaultdict(list)
    for receipt, sku_id in lot_rows:
        if receipt.id not in protected:
            lots[sku_id].append(receipt)
    for order in orders:
        by_sku[order.sku_id].append(order)
    snapshot = db.scalar(select(WarehouseStockSnapshot).where(WarehouseStockSnapshot.tenant_id == tenant)
        .order_by(WarehouseStockSnapshot.as_of.desc(), WarehouseStockSnapshot.created_at.desc(), WarehouseStockSnapshot.id.desc()).limit(1))
    from .onec_stock import warehouse_freshness
    freshness = warehouse_freshness(db, tenant)
    from ..warehouse_stock_models import FulfillmentDecision
    mapping_blockers = defaultdict(list)
    for decision in db.scalars(select(FulfillmentDecision).where(FulfillmentDecision.tenant_id == tenant,
            FulfillmentDecision.status.not_in(('confirmed_claude', 'confirmed_human')))):
        proposal = decision.proposal
        targets = [proposal.get('sku_id'), *(c['sku_id'] for c in proposal.get('components', []))]
        for sid in targets:
            if sid:
                mapping_blockers[sid].append('Требует подтверждения сопоставление фулфилмента: '+decision.code)
    # A later physical snapshot already excludes dispatched goods. Without
    # dated reconciliation we cannot distinguish that case from an untouched
    # manual stock value, so keep an explicit blocker instead of buying twice.
    for shipment in shipments:
        reconciled=bool(snapshot and snapshot.as_of>=business_day(shipment.updated_at)
            and instant(snapshot.created_at)>=instant(shipment.updated_at))
        sent_unknown=shipment.sent_units>0 and not reconciled
        held=0 if shipment.accepted_final else max(0,shipment.planned_units-shipment.sent_units)+(max(0,shipment.sent_units-shipment.accepted_units) if sent_unknown else 0)
        reserved[shipment.sku_id]+=held
        shipment_details[shipment.sku_id].append({'id':shipment.id,'version':shipment.version,'reserved':held,'sent_unreconciled':sent_unknown,
            'provider':shipment.channel.lower(),'account':shipment.account_label,'planned_on':str(shipment.planned_on),
            'inbound':0 if shipment.accepted_final else max(0,shipment.planned_units-shipment.accepted_units)})
    result = {}
    for sku in skus:
        own = inventory.summarize_lots(sku, lots[sku.id], day)
        own['reserved_shipments'] = reserved[sku.id]
        own['free'] = max(0, own['available'] - reserved[sku.id])
        own['over_reserved'] = reserved[sku.id] > own['available']
        own['shipment_reconciliation_required']=any(s['sent_unreconciled'] for s in shipment_details[sku.id])
        result[sku.id] = {'today': day, 'velocity_days': velocity_days, 'default_safety': default_safety,
                          'default_lead': default_lead, 'own': own, 'orders': [], 'quotes': [], 'money_visible': costs(user),
            'fulfillment_blockers': mapping_blockers[sku.id],
            'warehouse_as_of': str(snapshot.as_of) if snapshot else None,
            'warehouse_freshness': freshness,
            'stock_days': stock_days[sku.id],
            'pending_units': sum(m.quantity for m in pending_rows if m.sku_id == sku.id),
            'pending_movements': sum(m.sku_id == sku.id for m in pending_rows),
            'lots': [{'id': r.id, 'version': r.version, 'lot': r.lot, 'remaining': r.remaining,
                'expires_on': str(r.expires_on), 'quarantined': r.quarantined,
                'usable': not r.quarantined and r.expires_on > day} for r in sorted(lots[sku.id], key=lambda r: (r.expires_on, r.id))],
            'shipments': shipment_details[sku.id]}
        for order in sorted(by_sku[sku.id], key=lambda o: (o.expected_on, o.id)):
            if order.status not in {'draft', 'approved', 'in_transit'}:
                continue
            accepted = received.get(order.id, 0)
            result[sku.id]['orders'].append({'id': order.id, 'version': order.version, 'supplier_id': order.supplier_id,
                'status': order.status, 'quantity': order.quantity, 'received': accepted,
                'outstanding': max(0, order.quantity-accepted), 'expected_on': str(order.expected_on),
                'overdue': order.status != 'draft' and order.expected_on < day and order.quantity > accepted,
                'href': '/supply/orders/'+order.id})
    if costs(user) and ids:
        quotes = bounded(db, select(Quote).where(Quote.tenant_id == tenant, Quote.sku_id.in_(ids), Quote.rate_date >= day-timedelta(days=30), Quote.rate_date <= day))
        for quote in quotes:
            amount, unit = quote_totals(quote)
            result[quote.sku_id]['quotes'].append({'id': quote.id, 'supplier_id': quote.supplier_id, 'quantity': quote.quantity,
                'unit_cost': str(unit), 'amount': str(amount), 'source_ref': quote.source, 'rate_date': str(quote.rate_date)})
        active = [o.id for o in orders if o.status in {'approved', 'in_transit'}]
        plans = bounded(db, select(OrderPaymentPlan).where(OrderPaymentPlan.tenant_id == tenant, OrderPaymentPlan.order_id.in_(active), OrderPaymentPlan.status == 'ready')) if active else []
        views = order_payments.calendar_views(db, user, plans, day-timedelta(days=3650), day+timedelta(days=3660))
        plan_orders = {p.id: p.order_id for p in plans}
        for view in views:
            order = by_order[plan_orders[view['id']]]
            target = next(o for o in result[order.sku_id]['orders'] if o['id'] == order.id)
            target['payment_plan_id'] = view['id']
            target['payment_current'] = view['source_current']
            target['payments'] = [{'day': str(s['due_on']), 'label': s['label'], 'remaining': order_payments.money(s['remaining_units']),
                'overdue': s['due_on'] < day and s['remaining_units'] > 0} for s in view['stages']]
    return result


def project(line, product, evidence, parameter=None, *, money_visible=False):
    """Allocate common own stock once and count only orders due in the horizon."""
    day = evidence['today']
    velocity_days = evidence.get('velocity_days', 30)
    lead = line['lead_days']
    horizon = line['target_days'] + (lead or 0)
    arrival = day + timedelta(days=lead or 0)
    end = day + timedelta(days=horizon)
    orders = evidence['orders']
    drafts = [o for o in orders if o['status'] == 'draft']
    incoming = sum(o['outstanding'] for o in orders if o['status'] != 'draft' and day <= date.fromisoformat(o['expected_on']) <= end)
    overdue = sum(o['outstanding'] for o in orders if o['overdue'])
    own = evidence['own']
    # Lots which expire before a supplier delivery cannot cover demand for
    # that entire horizon. Keep them visible for a separate dispatch decision.
    held = own['reserved_shipments']
    expiring = 0
    for lot in sorted(evidence['lots'], key=lambda r: (r['expires_on'], r['id'])):
        if not lot['usable']: continue
        allocated = min(held, lot['remaining'])
        held -= allocated
        if lot['expires_on'] <= str(arrival):
            expiring += lot['remaining'] - allocated
    available = max(0, own['free']-expiring)
    shortages, daily = [], Decimal(0)
    missing_history = False
    planning_channels=product.get('account_channels') or product['channels']
    for key, channel in planning_channels.items():
        if not product.get('unit_factor_confirmed',True) or not channel['sales_complete'] or channel['stock'] is None or channel.get('units') is None or not channel.get('stock_fresh',True):
            continue
        provider = channel.get('provider', key).lower()
        history_days = evidence.get('stock_days', {}).get(provider+':'+channel.get('account_id', key))
        if history_days is None:
            history_days = evidence.get('stock_days', {}).get(provider+':'+channel.get('account', ''))
        days = channel.get('in_stock_days', history_days)
        if days is None and 'stock_days' in evidence or days == 0:
            missing_history = True
        rate = Decimal(channel['units'])/Decimal(days or velocity_days)
        inbound = sum(s.get('inbound', 0) for s in evidence['shipments']
            if not channel.get('bundle_component') and s.get('provider') == provider
            and (s.get('account') in {None, channel.get('account')} or sum(c.get('provider', k).lower() == provider and not c.get('bundle_component') for k, c in planning_channels.items()) == 1)
            and s.get('planned_on', str(day)) <= str(end))
        daily += rate
        deficit = max(Decimal(0), rate*horizon-channel['stock']-inbound)
        shortages.append({'key':key,'provider':channel.get('provider',key),'account':channel.get('account'),'stock': channel['stock'], 'inbound': inbound, 'in_stock_days': days,
            'bundle_component': channel.get('bundle_component', False), 'bundle_id': channel.get('bundle_id'),
            'bundle_available': channel.get('bundle_available', 0), 'daily': str(rate),
            'need': int(deficit.to_integral_value(rounding=ROUND_CEILING)),
            'stockout_on': str(day+timedelta(days=int(Decimal(channel['stock'])/rate))) if rate else None})
    def demand_gap(offset):
        total, kits, pools = Decimal(0), defaultdict(Decimal), {}
        due = str(day+timedelta(days=offset))
        for channel in shortages:
            inbound = sum(s.get('inbound', 0) for s in evidence['shipments']
                if not channel['bundle_component'] and s.get('provider') == channel['provider']
                and (s.get('account') in {None, channel.get('account')} or sum(
                    c.get('provider', k).lower() == channel['provider'] and not c.get('bundle_component')
                    for k, c in planning_channels.items()) == 1) and s.get('planned_on', str(day)) <= due)
            need = Decimal(channel['daily'])*offset-channel['stock']-inbound
            total += need
            if channel['bundle_id']:
                kits[channel['bundle_id']] += max(Decimal(0), need)
                pools[channel['bundle_id']] = channel['bundle_available']
        ready_kits = sum((min(need, pools[identity]) for identity, need in kits.items()), Decimal(0))
        return max(Decimal(0), total - ready_kits)
    raw = demand_gap(horizon)
    net = max(Decimal(0), raw-available-incoming)
    moq, pack = line['moq'], line['pack_size']
    constraints_known = line['parameters_complete'] and moq is not None and pack is not None and lead is not None
    quantity = int((max(net, Decimal(moq))/pack).to_integral_value(rounding=ROUND_CEILING))*pack if net and constraints_known else 0
    reason = line['reason']
    valid = line['estimate_quantity'] is not None
    blockers = list(evidence.get('fulfillment_blockers', []))
    if missing_history:
        blockers.append('Нет истории дней с положительным остатком: подтвердите спрос перед заказом')
    if not product.get('unit_factor_confirmed',True):
        blockers.append('Подтвердите единицы продажи и упаковки')
    if any(not c['sales_complete'] or c['stock'] is None or c.get('units') is None or not c.get('stock_fresh', True) for c in planning_channels.values()):
        blockers.append('Обновите продажи и остатки всех площадок перед заказом')
    if not own['consistent']:
        blockers.append('Остатки партий превышают физический запас: сверьте склад')
    if own['over_reserved']:
        blockers.append('Планы отгрузок превышают доступный запас: сверьте резерв')
    if own.get('shipment_reconciliation_required'):
        blockers.append('Сверьте физический остаток после отправки открытых поставок')
    for shipment in evidence['shipments']:
        channels = [c for key, c in planning_channels.items() if not c.get('bundle_component')
            and c.get('provider', key).lower() == shipment.get('provider')]
        if shipment.get('inbound', 0) and (not channels or len(channels) > 1 and not any(c.get('account') == shipment.get('account') for c in channels)):
            blockers.append('Сопоставьте кабинет плана поставки с каналом спроса')
            break
    freshness = evidence.get('warehouse_freshness', {})
    if freshness.get('stock_fresh') is False:
        blockers.append(freshness['reason'])
    elif not freshness and evidence['warehouse_as_of'] and evidence['warehouse_as_of'] < str(day-timedelta(days=2)) and own['physical'] > 0:
        blockers.append('Обновите остатки склада фулфилмента: снимок старше двух дней')
    if overdue:
        blockers.append(f'Есть просроченный заказ {overdue} шт.')
    if evidence.get('pending_movements'):
        blockers.append('Есть движения в пути к учёту фулфилмента: сверьте документы со снимком')
    if product.get('is_bundle'):
        blockers.append('Наборы не закупаются: спрос разложен на составляющие')
    if product.get('bundle_error'):
        blockers.append(product['bundle_error'])
    if drafts:
        blockers.append('Есть черновик заказа: проверьте его перед новой закупкой')
    if parameter and parameter.shelf_life_days and daily and Decimal(available)+incoming+quantity > daily*parameter.shelf_life_days:
        blockers.append('MOQ и запас превышают прогноз продаж до окончания срока годности')
    deadline = min((s['stockout_on'] for s in shortages if s['stockout_on']), default=None)
    early, horizon_gap, first_gap = Decimal(0), Decimal(0), None
    for offset in range(1, horizon+1):
        due = str(day+timedelta(days=offset))
        delivered = sum(o['outstanding'] for o in orders if o['status'] != 'draft' and str(day) <= o['expected_on'] <= due)
        shortage = demand_gap(offset)
        gap=max(Decimal(0),shortage-available-delivered)
        if gap>0 and first_gap is None:first_gap=due
        horizon_gap=max(horizon_gap,gap)
        if offset<=(lead or 0):early=max(early,gap)
    if quantity==0 and horizon_gap>0:
        blockers.append('До существующей поставки возникает дефицит; ускорьте или перенесите заказ')
    if blockers and not valid:
        line['reason'] = blockers[0]
    if valid:
        reason = (line.get('conditions') or {}).get('reason') or 'Заполните параметры закупки' if not line['parameters_complete'] else blockers[0] if blockers else None
        line.update(estimate_quantity=quantity, quantity=quantity if line['parameters_complete'] and not blockers else None,
            enough=quantity == 0 and line['parameters_complete'] and not blockers,
            reason=reason or ('Заполните параметры закупки' if not line['parameters_complete'] else None))
    line['stock_fresh'] = freshness.get('stock_fresh')
    line['pipeline'] = {'own': own, 'available_for_horizon': available, 'own_used': min(available, int(raw.to_integral_value(rounding=ROUND_CEILING))),
        'warehouse_freshness': freshness, 'expiring_before_arrival': expiring,
        'incoming': incoming, 'overdue': overdue, 'gross_need': int(raw.to_integral_value(rounding=ROUND_CEILING)), 'net_need': str(net),
        'early_gap': max(0, int(early.to_integral_value(rounding=ROUND_CEILING))),
        'horizon_gap':int(horizon_gap.to_integral_value(rounding=ROUND_CEILING)),'first_gap_on':first_gap,
        'expected_on': str(arrival), 'horizon_until': str(end),
        'order_by': str(date.fromisoformat(first_gap)-timedelta(days=lead or 0)) if first_gap else None,
        'warehouse_as_of': evidence['warehouse_as_of'], 'orders': orders,
        'rounding': {'moq': moq, 'pack_size': pack, 'rounded_quantity': quantity},
        'pending_units': evidence.get('pending_units', 0),
        'warnings': [f'Нет истории дней с положительным остатком: оценка по календарному периоду ({velocity_days} дн.)'] if any(c['in_stock_days'] is None for c in shortages) else [],
        'lots': evidence['lots'][:20], 'lots_total': len(evidence['lots']), 'channels': shortages, 'blockers': blockers,
        'basis': 'catalog_units_registered_warehouse_and_open_orders',
        'calculation': {'daily': str(daily), 'horizon': horizon, 'channel_need': str(raw)}}
    if money_visible:
        price, source, quote_id = None, None, None
        quoted = [q for q in evidence['quotes'] if q['supplier_id'] == line['supplier_id'] and q['quantity'] == quantity]
        if quoted:
            quote = max(quoted, key=lambda q: (q['rate_date'], q['id']))
            price, source, quote_id = Decimal(quote['unit_cost']), quote['source_ref'], quote['id']
        elif parameter and parameter.unit_price is not None:
            price, source = parameter.unit_price.quantize(CENT, rounding=ROUND_HALF_UP), parameter.source_ref
        active = [o for o in orders if o['status'] != 'draft']
        payments = [p for o in active if o.get('payment_current') for p in o.get('payments', [])]
        line['funding'] = {'unit_cost': str(price) if price is not None else None,
            'amount': str((price*quantity).quantize(CENT)) if valid and constraints_known and not blockers and price is not None else None,
            'source_ref': source, 'quote_id': quote_id,
            'unpaid': str(sum((Decimal(p['remaining']) for p in payments), Decimal(0)).quantize(CENT)),
            'overdue_payments': str(sum((Decimal(p['remaining']) for p in payments if p['overdue']), Decimal(0)).quantize(CENT)),
            'unplanned_orders': sum(not o.get('payment_current', False) for o in active), 'currency': 'RUB'}
    # Guard the exact source view used by the author of an order.
    line['recommendation_hash'] = digest({'product': {k:v for k,v in product.items() if k not in {'cost','price','margin','revenue'}},
        'line': line, 'evidence': evidence})
    return line
