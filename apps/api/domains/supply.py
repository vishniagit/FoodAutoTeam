from ..security import effective_roles
from ..services.supplier_quote_page import quote_totals
from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, update, text
from sqlalchemy.exc import IntegrityError
from ..models import SKU, now
from ..workspace_models import PurchaseOrder, Quote, Receipt, SalesDay, Supplier, ProductPolicy, InventoryIssue
from ..security import db_session, permissions, require
from ..services.audit import log
from ..services.marketplace_reports import today
from ..services import inventory
from ..services.approval_gates import consume_gate
from ..services.inventory import stock_summary
from ..services import procurement_conditions as purchase_conditions
from ..services.operations import claim, emit, exception_task, forecast, money, owned, recommend_quantity, resolve_task

router = APIRouter(tags=['supply'])


class SupplierInput(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    country: str = Field(min_length=2, max_length=100)
    language: str = Field(default='Русский', min_length=2, max_length=60)
    lead_days: int = Field(default=14, ge=1, le=365)
    moq: int = Field(default=1, ge=1, le=1000000)
    pack_size: int = Field(default=1, ge=1, le=1000000)


@router.post('/suppliers', status_code=201)
def supplier_create(body: SupplierInput, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    s = Supplier(tenant_id=user['tenant_id'], **body.model_dump())
    db.add(s)
    try: db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Поставщик с таким названием уже есть')
    log(db, user, 'supplier.created', {'id': s.id, 'name': s.name})
    db.commit()
    return {'id': s.id}


@router.get('/suppliers')
def suppliers(user=Depends(require('suppliers.read')), db=Depends(db_session)):
    tenant = user['tenant_id']
    orders = db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant)).all()
    receipts = list(db.scalars(select(Receipt).where(Receipt.tenant_id == tenant)))
    result = []
    for s in db.scalars(select(Supplier).where(Supplier.tenant_id == tenant).order_by(Supplier.name)):
        order_ids = {o.id for o in orders if o.supplier_id == s.id}
        facts = [r for r in receipts if r.order_id in order_ids]
        received = sum(r.received for r in facts)
        defects = sum(r.defective for r in facts)
        defect_pct = Decimal(defects) / received * 100 if received else None
        result.append({**{k: getattr(s, k) for k in ('id', 'name', 'country', 'language', 'lead_days', 'moq', 'pack_size', 'status', 'version')}, 'received': received, 'defect_pct': str(money(defect_pct)) if defect_pct is not None else None, 'quality_rating': str(money(100 - defect_pct)) if defect_pct is not None else None, 'rating_source': 'Доля годных единиц из актов приёмки' if facts else 'Нет актов приёмки'})
    return result


class SupplierStatus(BaseModel):
    version: int = Field(ge=1)
    status: Literal['found', 'rfq', 'quoted', 'samples', 'evaluation', 'contract', 'active', 'blocked']


@router.patch('/suppliers/{supplier_id}')
def supplier_status(supplier_id: str, body: SupplierStatus, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    s = owned(db, Supplier, supplier_id, user['tenant_id'])
    allowed = {'found': {'rfq', 'blocked'}, 'rfq': {'quoted', 'blocked'}, 'quoted': {'samples', 'blocked'}, 'samples': {'evaluation', 'blocked'}, 'evaluation': {'contract', 'blocked'}, 'contract': {'active', 'blocked'}, 'active': {'blocked'}, 'blocked': {'found'}}
    if body.status not in allowed[s.status]: raise HTTPException(422, 'Недопустимый переход поставщика')
    claim(db, s, body.version)
    s.status = body.status
    log(db, user, 'supplier.status_changed', {'id': s.id, 'status': s.status})
    db.commit()
    return {'version': s.version, 'status': s.status}


class QuoteInput(BaseModel):
    supplier_id: str
    sku_id: str
    quantity: int = Field(ge=1, le=10000000)
    unit_price: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    shipping: Decimal = Field(default=Decimal('0'), ge=0, max_digits=18, decimal_places=2)
    duties: Decimal = Field(default=Decimal('0'), ge=0, max_digits=18, decimal_places=2)
    tax: Decimal = Field(default=Decimal('0'), ge=0, max_digits=18, decimal_places=2)
    certification: Decimal = Field(default=Decimal('0'), ge=0, max_digits=18, decimal_places=2)
    currency: Literal['RUB', 'USD', 'CNY', 'EUR'] = 'RUB'
    exchange_rate: Decimal = Field(default=Decimal('1'), gt=0, max_digits=18, decimal_places=6)
    rate_date: date
    source: str = Field(min_length=3, max_length=2000)

    @model_validator(mode='after')
    def rub_rate(self):
        if self.currency == 'RUB' and self.exchange_rate != 1: raise ValueError('Для RUB курс должен быть 1')
        return self


@router.post('/supplier-quotes', status_code=201)
def quote_create(body: QuoteInput, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    owned(db, Supplier, body.supplier_id, user['tenant_id'])
    owned(db, SKU, body.sku_id, user['tenant_id'])
    row = Quote(tenant_id=user['tenant_id'], **body.model_dump())
    db.add(row)
    log(db, user, 'supplier.quote_created', {'supplier_id': body.supplier_id, 'sku_id': body.sku_id})
    db.commit()
    return {'id': row.id}


@router.get('/supplier-quotes')
def quotes(user=Depends(require('suppliers.read')), db=Depends(db_session)):
    result = []
    for q in db.scalars(select(Quote).where(Quote.tenant_id == user['tenant_id']).order_by(Quote.created_at.desc())):
        tco, unit = quote_totals(q)
        result.append({**{k: str(getattr(q, k)) if isinstance(getattr(q, k), Decimal) else getattr(q, k) for k in ('id', 'supplier_id', 'sku_id', 'quantity', 'unit_price', 'shipping', 'duties', 'tax', 'certification', 'currency', 'exchange_rate', 'rate_date', 'source')}, 'tco_rub': str(tco), 'unit_tco': str(unit) if unit is not None else None, 'rate_source': 'Ручной ввод; автоматический курс ЦБ не подключён'})
    return result


@router.get('/suppliers/{supplier_id}/rfq')
def rfq(supplier_id: str, sku_id: str, user=Depends(require('suppliers.read')), db=Depends(db_session)):
    s, sku = owned(db, Supplier, supplier_id, user['tenant_id']), owned(db, SKU, sku_id, user['tenant_id'])
    return {'supplier': s.name, 'language': 'Русский', 'requested_language': s.language, 'text': f'Запрос коммерческого предложения: {sku.name} ({sku.code}).\nПросим указать цену по объёмам, MOQ, кратность упаковки, срок производства, условия оплаты, Incoterms, состав и упаковку, срок годности, сертификаты и стоимость образцов.\nПросим отдельно указать доставку и валюту расчётов.', 'sent': False}


class OrderInput(BaseModel):
    supplier_id: str
    sku_id: str
    quantity: int = Field(ge=1, le=10000000)
    unit_cost: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    expected_on: date
    note: str = Field(default='', max_length=2000)
    conditions_fingerprint: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    supplier_selection_id: str | None = Field(default=None, max_length=64)
    trial_sample_id: str | None = Field(default=None, max_length=64)


@router.post('/purchase-orders', status_code=201)
def order_create(body: OrderInput, user=Depends(require('procurement.order.write')), db=Depends(db_session)):
    basis = purchase_conditions.locked(db, user['tenant_id'], body.sku_id, body.supplier_id)
    purchase_conditions.check_expected(basis, body.conditions_fingerprint)
    if body.expected_on < today(): raise HTTPException(422, 'Дата поступления не может быть в прошлом (МСК)')
    sku = owned(db, SKU, body.sku_id, user['tenant_id'])
    if sku.status in ('paused', 'archived'): raise HTTPException(422, 'Товар отключён (пауза или выведен): закупка и изменение цены недоступны')
    from ..services.replenishment import is_kit
    if is_kit(db, user['tenant_id'], sku.id):
        raise HTTPException(422, 'Наборы не закупаются: закажите составляющие')
    from ..services.committee_launch import plan_for_sku
    from ..services import supplier_research_samples, supplier_selection
    if body.trial_sample_id and body.supplier_selection_id:
        raise HTTPException(422, 'Укажите либо пробную партию, либо основание серийной закупки')
    trial = supplier_research_samples.prepare_trial(db, user, body, body.trial_sample_id) if body.trial_sample_id else None
    plan_for_sku(db, user, sku.id, 'before_purchase', order=body, trial=trial)
    if body.supplier_selection_id:
        supplier_selection.validate_order_selection(db, user, body.supplier_selection_id, body)
        basis['pp3_selection_id'] = body.supplier_selection_id
    if trial:
        if basis['state'] == 'blocked':
            raise HTTPException(422, basis['reason'])
        basis['pp3_trial_sample_id'] = trial.sample_id
    existing = db.scalar(select(PurchaseOrder.id).where(PurchaseOrder.tenant_id == user['tenant_id'],
        PurchaseOrder.sku_id == sku.id, PurchaseOrder.status.in_(['draft', 'approved', 'in_transit'])).limit(1))
    if not trial:
        purchase_conditions.validate_quantity(basis, body.quantity, require_complete=True)
    row = PurchaseOrder(tenant_id=user['tenant_id'], conditions_basis=basis, **body.model_dump(exclude={'conditions_fingerprint', 'supplier_selection_id', 'trial_sample_id'}))
    db.add(row)
    db.flush()
    if trial:
        trial.order_id = row.id
        log(db, user, 'supplier_sample.trial_order_linked', {'id': trial.sample_id, 'order_id': row.id})
    exception_task(db, user['tenant_id'], 'purchase_order_approve', row.id, f'Утвердить заказ на {money(row.quantity * row.unit_cost)} ₽', 'head')
    emit(db, user['tenant_id'], 'purchase_order.created', {'order_id': row.id})
    log(db, user, 'purchase.created', {'id': row.id, **body.model_dump(mode='json')})
    db.commit()
    return {'id': row.id, 'version': row.version, 'status': row.status, 'conditions': basis, 'warnings': ['У товара уже есть открытый заказ '+existing] if existing else []}


@router.get('/purchase-orders')
def orders(user=Depends(require('procurement.read')), db=Depends(db_session)):
    result = []
    cost_visible = 'finance.read' in permissions(user) or 'buyer' in effective_roles(user)
    for o in db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == user['tenant_id']).order_by(PurchaseOrder.expected_on)):
        accepted = sum(r.received for r in db.scalars(select(Receipt).where(Receipt.tenant_id == user['tenant_id'], Receipt.order_id == o.id)))
        item = {'accepted': accepted, 'outstanding': max(0, o.quantity - accepted), **{k: getattr(o, k) for k in ('id', 'supplier_id', 'sku_id', 'quantity', 'expected_on', 'status', 'version', 'approved_by', 'note')}}
        if cost_visible: item.update(unit_cost=str(o.unit_cost), total=str(money(o.quantity * o.unit_cost)))
        result.append(item)
    return result


class OrderAction(BaseModel):
    version: int = Field(ge=1)
    quantity: int | None = Field(default=None, ge=1, le=10000000)
    conditions_fingerprint: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    action: Literal['approve', 'ship', 'cancel', 'reschedule', 'refresh_conditions']
    expected_on: date | None = None
    note: str = Field(default='', max_length=2000)


@router.patch('/purchase-orders/{order_id}')
def order_action(order_id: str, body: OrderAction, user=Depends(require('procurement.write')), db=Depends(db_session)):
    if db.get_bind().dialect.name == 'sqlite':
        db.execute(text('UPDATE purchase_orders SET id=id WHERE 0=1'))
    if body.quantity is not None and body.action != 'refresh_conditions': raise HTTPException(422, 'Количество уточняется при обновлении оснований черновика')
    o = owned(db, PurchaseOrder, order_id, user['tenant_id'])
    # Shared lock chain Order -> SKU: incoming-date/status writers must
    # serialize with supply risk and receipt inventory source snapshots.
    owned(db, SKU, o.sku_id, user['tenant_id'])
    if body.action == 'approve' and not effective_roles(user) & {'head', 'admin'}: raise HTTPException(403, 'Заказ утверждает руководитель')
    targets = {'approve': ('draft', 'approved'), 'ship': ('approved', 'in_transit')}
    if body.action in targets and o.status != targets[body.action][0]: raise HTTPException(422, 'Недопустимый переход заказа')
    if o.status in {'received', 'cancelled'}: raise HTTPException(422, 'Заказ уже закрыт')
    if body.action == 'reschedule' and body.expected_on and body.expected_on < today(): raise HTTPException(422, 'Дата поступления не может быть в прошлом (МСК)')
    if body.action == 'reschedule' and (not body.expected_on or not body.note.strip()): raise HTTPException(422, 'Укажите новую дату и причину')
    audit = {'id': o.id, **body.model_dump(mode='json')}
    if body.action in {'approve', 'refresh_conditions'}:
        if o.status != 'draft': raise HTTPException(422, 'Основания обновляются только у черновика заказа')
        basis = purchase_conditions.locked(db, user['tenant_id'], o.sku_id, o.supplier_id)
        purchase_conditions.check_expected(basis, body.conditions_fingerprint)
        checked_quantity = body.quantity if body.action == 'refresh_conditions' and body.quantity is not None else o.quantity
        from ..services import supplier_research_samples, supplier_selection
        trial_id = o.conditions_basis.get('pp3_trial_sample_id')
        selection_id = o.conditions_basis.get('pp3_selection_id')
        trial = supplier_research_samples.link_for(db, user['tenant_id'], trial_id) if trial_id else None
        if trial_id and (not trial or trial.order_id != o.id):
            raise HTTPException(409, 'Основание пробной партии изменилось')
        if trial and checked_quantity != o.quantity:
            raise HTTPException(422, 'Количество пробной партии задано в запросе образца')
        if not trial:
            purchase_conditions.validate_quantity(basis, checked_quantity, require_complete=True)
        if trial_id:
            basis['pp3_trial_sample_id'] = trial_id
        if selection_id:
            basis['pp3_selection_id'] = selection_id
        if body.action == 'refresh_conditions':
            claim(db, o, body.version)
            o.conditions_basis = basis
            o.quantity = checked_quantity
            log(db, user, 'purchase.conditions_refreshed', {'id': o.id, 'fingerprint': basis['fingerprint'], 'source_versions': [{key: source[key] for key in ('kind', 'id', 'version')} for source in basis['sources']]})
            db.commit()
            return {'status': o.status, 'version': o.version, 'conditions': basis}
        problem = purchase_conditions.approval_state(o, basis)
        if problem: raise HTTPException(409, problem)
        from ..services.committee_launch import plan_for_sku, set_milestone
        if selection_id:
            supplier_selection.validate_order_selection(db, user, selection_id, o)
        plan = plan_for_sku(db, user, o.sku_id, 'before_purchase', candidate=o, authorize_spend=True, trial=trial)
        consume_gate(db, user, 'purchase_order', o, 'approve')
        audit['launch_plan_id'] = ''
        if plan and not plan.launched_on:
            audit['launch_plan_id'] = plan.id
            if not trial:
                set_milestone(db, user, plan, 'purchase', status='in_progress', due=o.expected_on,
                              assign_initial_due=True, reason='Срок из согласованного заказа')
        if trial:
            supplier_research_samples.fund_trial(db, user, o, trial)
    claim(db, o, body.version)
    if body.action in targets:
        o.status = targets[body.action][1]
        if body.action == 'approve':
            o.approved_by = user['id']
            resolve_task(db, user['tenant_id'], 'purchase_order_approve', o.id)
            exception_task(db, user['tenant_id'], 'purchase_payment', o.id, f'Подготовить оплату заказа на {money(o.quantity * o.unit_cost)} ₽', 'finance')
    elif body.action == 'cancel':
        o.status = 'cancelled'
        for kind in ['purchase_order_approve', 'purchase_payment', 'supply_delayed']: resolve_task(db, user['tenant_id'], kind, o.id)
    else:
        previous = o.expected_on
        o.expected_on = body.expected_on
        if body.expected_on > previous:
            exception_task(db, user['tenant_id'], 'supply_delayed', o.id, f'Перенос поступления: {previous} → {body.expected_on}', 'buyer')
            emit(db, user['tenant_id'], 'supply.delayed', {'order_id': o.id, 'from': str(previous), 'to': str(body.expected_on)})
    risk = None
    if body.action == 'reschedule' and body.expected_on > previous:
        from ..services.supply_risk_runtime import auto_reschedule
        db.flush()
        risk = auto_reschedule(db, user, o, previous)
    o.note = body.note or o.note
    log(db, user, 'purchase.changed', audit)
    db.commit()
    return {'status': o.status, 'version': o.version, **({'supply_risk': risk} if risk else {})}


class ReceiptInput(BaseModel):
    version: int = Field(ge=1)
    received: int = Field(ge=1, le=10000000)
    defective: int = Field(default=0, ge=0, le=10000000)
    expires_on: date
    lot: str = Field(min_length=1, max_length=120)
    note: str = Field(default='', max_length=2000)
    close_order: bool = True
    quarantined: bool = False

    @model_validator(mode='after')
    def quantities(self):
        if self.defective > self.received: raise ValueError('Брак больше принятого количества')
        return self


@router.post('/purchase-orders/{order_id}/receipt', status_code=201)
def receive(order_id: str, body: ReceiptInput, user=Depends(require('procurement.write')), db=Depends(db_session)):
    o = owned(db, PurchaseOrder, order_id, user['tenant_id'])
    if o.status not in {'approved', 'in_transit'}: raise HTTPException(422, 'Приёмка доступна для согласованного заказа или заказа в пути')
    if body.expires_on <= today() and not body.quarantined: raise HTTPException(422, 'Истёкший срок годности; приёмка в годный запас запрещена')
    accepted = sum(r.received for r in db.scalars(select(Receipt).where(Receipt.tenant_id == user['tenant_id'], Receipt.order_id == o.id)))
    if accepted + body.received > o.quantity and not body.close_order: raise HTTPException(422, 'При излишке закройте заказ и зафиксируйте расхождение')
    if not body.close_order and accepted + body.received == o.quantity: raise HTTPException(422, 'Все единицы получены: закройте заказ')
    claim(db, o, body.version)
    sku = owned(db, SKU, o.sku_id, user['tenant_id'])
    receipt = Receipt(tenant_id=user['tenant_id'], order_id=o.id, remaining=body.received - body.defective, **body.model_dump(exclude={'version', 'close_order'}))
    db.add(receipt)
    db.flush()
    inventory.expect(db, user, sku.id, 'receipt', receipt.id, body.received - body.defective)
    if body.quarantined:
        receipt.quarantine_reason = body.note or 'Карантин при приёмке'
        exception_task(db, user['tenant_id'], 'lot_quarantine', receipt.id, f'Проверьте карантин партии {body.lot}', 'logistician')
    o.status = 'received' if body.close_order else 'in_transit'
    if body.close_order: resolve_task(db, user['tenant_id'], 'supply_delayed', o.id)
    if body.close_order and accepted + body.received != o.quantity:
        exception_task(db, user['tenant_id'], 'acceptance_mismatch', o.id, f'Приёмка: заказано {o.quantity}, принято {accepted + body.received}', 'logistician')
    if body.defective:
        exception_task(db, user['tenant_id'], 'quality_claim', o.id, f'Претензия поставщику: {body.defective} единиц брака', 'buyer')
    emit(db, user['tenant_id'], 'receipt.created', {'order_id': o.id, 'received': body.received, 'defective': body.defective})
    log(db, user, 'purchase.received', {'order_id': o.id, **body.model_dump(mode='json')})
    db.commit()
    return {'id': receipt.id, 'good_units': body.received - body.defective, 'status': o.status, 'version': o.version, 'outstanding': max(0, o.quantity - accepted - body.received), 'surplus': max(0, accepted + body.received - o.quantity), 'awaiting_onec': True}


@router.get('/receipts')
def receipts(user=Depends(require('procurement.read')), db=Depends(db_session)):
    return [{k: getattr(r, k) for k in ('id', 'order_id', 'received', 'defective', 'expires_on', 'lot', 'note', 'remaining')} for r in db.scalars(select(Receipt).where(Receipt.tenant_id == user['tenant_id']))]


@router.get('/procurement/recommendation')
def recommendation(sku_id: str, supplier_id: str, user=Depends(require('procurement.read')), db=Depends(db_session)):
    sku = owned(db, SKU, sku_id, user['tenant_id'])
    supplier = owned(db, Supplier, supplier_id, user['tenant_id'])
    days = db.scalars(select(SalesDay).where(SalesDay.tenant_id == user['tenant_id'], SalesDay.sku_id == sku_id, SalesDay.day <= today())).all()
    # Sum channels by day before forecasting; otherwise multi-channel history
    # would incorrectly average channel observations rather than total demand.
    daily = {}
    from types import SimpleNamespace
    for d in days:
        row = daily.setdefault(d.day, SimpleNamespace(day=d.day, stock=0, units=0))
        row.units += d.units
        row.stock += d.stock
    from ..services import calc_settings
    prediction = forecast(list(daily.values()), training_days=calc_settings.get(db, user['tenant_id'], 'supply.forecast_days'))
    policy = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == user['tenant_id'], ProductPolicy.sku_id == sku_id))
    transit = sum(max(0, o.quantity - sum(r.received for r in db.scalars(select(Receipt).where(Receipt.tenant_id == user['tenant_id'], Receipt.order_id == o.id)))) for o in db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == user['tenant_id'], PurchaseOrder.sku_id == sku_id, PurchaseOrder.status.in_(['approved', 'in_transit']))))
    from ..services.scoped_planning import registered_parameters
    from ..services.marketplace_reports import today as purchasing_day
    parameters=registered_parameters(db,user['tenant_id'],sku_id,supplier_id,purchasing_day(),
        {'safety_days':policy.safety_days if policy else None,'shelf_life_days':policy.shelf_life_days if policy else None},{})
    if parameters.get('missing_parameters'): return {'forecast':prediction,'parameters':parameters,'quantity':None,'blocked':True,'reason':parameters.get('conditions_reason') or 'Заполните подтверждённые параметры закупки SKU'}
    if not prediction['reliable']: return {'forecast': prediction, 'quantity': 0, 'blocked': True, 'reason': 'Нужно не менее 14 дней наблюдений с доступным запасом'}
    balance = stock_summary(db, user['tenant_id'], sku)
    if not balance['consistent']:
        return {'forecast': prediction, 'stock_balance': balance, 'quantity': 0, 'blocked': True, 'reason': 'Партийный запас превышает физический: нужна сверка'}
    result = recommend_quantity(prediction['daily'], balance['available'], transit, parameters['lead_days'], parameters['safety_days'], parameters['moq'], parameters['pack_size'], parameters['shelf_life_days'])
    capacity = max(Decimal(0), Decimal(prediction['daily']) * parameters['shelf_life_days'] * Decimal('0.5') - sku.stock - transit)
    if result['quantity'] > capacity:
        result = {'quantity': 0, 'blocked': True, 'reason': 'Физический запас и MOQ превышают вместимость по сроку годности'}
    return {'forecast': prediction, 'stock': sku.stock, 'available_stock': balance['available'], 'stock_balance': balance, 'in_transit': transit, **result}


@router.get('/inventory/lots')
def inventory_lots(user=Depends(require('procurement.read')), db=Depends(db_session)):
    orders = {o.id: o for o in db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == user['tenant_id']))}
    return [{'id': r.id, 'sku_id': orders[r.order_id].sku_id, 'order_id': r.order_id,
             'lot': r.lot, 'received': r.received, 'defective': r.defective,
             'remaining': r.remaining, 'expires_on': r.expires_on,
             'expired': r.expires_on <= today(), 'version': r.version,
             'quarantined': r.quarantined, 'quarantine_reason': r.quarantine_reason}
            for r in db.scalars(select(Receipt).where(Receipt.tenant_id == user['tenant_id']).order_by(Receipt.expires_on, Receipt.created_at, Receipt.id))]


def lot_plan(db, tenant, sku_id, quantity):
    rows = db.scalars(select(Receipt).join(PurchaseOrder, PurchaseOrder.id == Receipt.order_id)
        .where(Receipt.tenant_id == tenant, PurchaseOrder.tenant_id == tenant,
               PurchaseOrder.sku_id == sku_id, Receipt.remaining > 0,
               Receipt.expires_on > today(), Receipt.quarantined.is_(False))
        .order_by(Receipt.expires_on, Receipt.created_at, Receipt.id).with_for_update(of=Receipt)).all()
    left, allocations = quantity, []
    protected = {m.reference for m in inventory.pending(db, tenant, sku_id) if m.kind == 'receipt'}
    for row in rows:
        if row.id in protected: continue
        take = min(left, row.remaining)
        if take:
            allocations.append({'receipt_id': row.id, 'lot': row.lot, 'expires_on': str(row.expires_on), 'quantity': take})
            left -= take
        if not left: break
    return allocations, left


@router.get('/inventory/plan')
def inventory_plan(sku_id: str, quantity: int, user=Depends(require('procurement.read')), db=Depends(db_session)):
    if not 1 <= quantity <= 10000000: raise HTTPException(422, 'Количество должно быть от 1 до 10000000')
    sku = owned(db, SKU, sku_id, user['tenant_id'])
    allocations, shortage = lot_plan(db, user['tenant_id'], sku_id, quantity)
    return {'allocations': allocations, 'shortage': shortage, 'stock': sku.stock,
            'available': shortage == 0 and sku.stock >= quantity,
            'policy': 'FEFO: только годные партии с остатком вне карантина; общий запас без актов не распределяется'}


class IssueInput(BaseModel):
    reference: str = Field(min_length=3, max_length=120, pattern=r'^\S(?:.*\S)?$')
    sku_id: str
    quantity: int = Field(ge=1, le=10000000)
    purpose: str = Field(min_length=3, max_length=2000, pattern=r'^\S(?:.*\S)?$')


@router.post('/inventory/issues', status_code=201)
def inventory_issue(body: IssueInput, user=Depends(require('procurement.write')), db=Depends(db_session)):
    # Serialize on SKU before reading lots; conditional updates also protect SQLite.
    sku = owned(db, SKU, body.sku_id, user['tenant_id'])
    previous = db.scalar(select(InventoryIssue).where(InventoryIssue.tenant_id == user['tenant_id'], InventoryIssue.reference == body.reference))
    if previous:
        if (previous.sku_id, previous.quantity, previous.purpose) != (body.sku_id, body.quantity, body.purpose):
            raise HTTPException(409, 'Номер операции уже использован с другими данными')
        return {'id': previous.id, 'allocations': previous.allocations, 'unchanged': True}
    allocations, shortage = lot_plan(db, user['tenant_id'], body.sku_id, body.quantity)
    if shortage or sku.stock < body.quantity: raise HTTPException(422, 'Недостаточно годного запаса по партиям')
    inventory.expect(db, user, sku.id, 'issue', body.reference, -body.quantity)
    for a in allocations:
        result = db.execute(update(Receipt).where(Receipt.id == a['receipt_id'], Receipt.tenant_id == user['tenant_id'], Receipt.remaining >= a['quantity'], Receipt.quarantined.is_(False), Receipt.expires_on > today()).values(remaining=Receipt.remaining - a['quantity'], version=Receipt.version + 1))
        if result.rowcount != 1: raise HTTPException(409, 'Остаток партии изменился; повторите расчёт')
    row = InventoryIssue(tenant_id=user['tenant_id'], **body.model_dump(), allocations=allocations, actor=user['id'])
    db.add(row)
    try: db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Номер операции уже использован; проверьте журнал')
    log(db, user, 'inventory.issued', {'id': row.id, **body.model_dump(), 'allocations': allocations})
    emit(db, user['tenant_id'], 'inventory.issued', {'issue_id': row.id, 'sku_id': sku.id, 'quantity': body.quantity})
    db.commit()
    return {'id': row.id, 'allocations': allocations, 'unchanged': False}


@router.get('/inventory/issues')
def inventory_issues(user=Depends(require('procurement.read')), db=Depends(db_session)):
    return [{k: getattr(r, k) for k in ('id', 'reference', 'sku_id', 'quantity', 'purpose', 'allocations', 'actor', 'created_at')}
            for r in db.scalars(select(InventoryIssue).where(InventoryIssue.tenant_id == user['tenant_id']).order_by(InventoryIssue.created_at.desc()))]
