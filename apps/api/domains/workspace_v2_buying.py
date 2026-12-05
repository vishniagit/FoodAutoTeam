"""Workspace replenishment calculations and purchasing commands."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..security import db_session, require
from ..models import SKU
from ..workspace_models import Supplier, PurchaseOrder
from ..services import workspace_v2 as read
from ..services.audit import log
from .workspace_v2_router import router


def days_word(n):
    """«1 день», «3 дня», «30 дней» — the setting may now change the window."""
    tail = n % 100
    word = 'дней' if 11 <= tail <= 14 else {1: 'день', 2: 'дня', 3: 'дня', 4: 'дня'}.get(n % 10, 'дней')
    return f'{n} {word}'

def supply_period(db, user):
    from ..services import calc_settings
    _, end = read.period()
    days = calc_settings.get(db, user['tenant_id'], 'supply.velocity_days')
    return end - timedelta(days=days-1), end


def supply_basis(db,user):
    """Primary supplier terms and the cover target, shared by the order list, the product card and rule S1."""
    from ..supplier_sku_models import SupplierSKUCondition
    from ..workspace_v2_models import WorkspaceSignalRule
    from ..supplier_sku_models import SKUProcurementParameter
    conditions={c.sku_id:c for c in db.scalars(select(SupplierSKUCondition).where(SupplierSKUCondition.tenant_id==user['tenant_id'],SupplierSKUCondition.assignment=='primary',SupplierSKUCondition.state=='active'))}
    suppliers={s.id:s for s in db.scalars(select(Supplier).where(Supplier.tenant_id==user['tenant_id'],Supplier.status!='blocked'))}
    # The same cover target as automation rule S1, so the task and this list agree.
    rule=db.scalar(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id==user['tenant_id'],WorkspaceSignalRule.code=='S1'))
    parameters={c.sku_id:c for c in db.scalars(select(SKUProcurementParameter).where(SKUProcurementParameter.tenant_id==user['tenant_id'],SKUProcurementParameter.effective_on<=read.period()[1]))}
    from ..services.replenishment import context
    from ..services.procurement_conditions import Context
    return conditions,suppliers,(rule.config if rule else {}).get('days',21),(rule.config if rule else {}).get('lead_days',0),parameters,context(db,user),Context(db,user['tenant_id'],read.period()[1])


def supply_cover(channels, velocity_days):
    """Days of stock in each comparable account in «Что заказать»."""
    return {key: Decimal(row['stock']) * velocity_days / Decimal(row['units'])
            for key, row in channels.items()
            if row['sales_complete'] and row['stock'] is not None and row.get('units')
            and row.get('stock_fresh', True)}


def supply_line(p,basis):
    """Calculate the supplier order for a product and surface local stockouts."""
    from decimal import ROUND_CEILING
    conditions,suppliers,target,rule_lead=basis[:4]
    parameters=basis[4].get(p['id']) if len(basis)>4 else None
    evidence = basis[5].get(p['id'], {}) if len(basis)>5 else {}
    velocity_days = evidence.get('velocity_days', 30)
    default_safety = evidence.get('default_safety')
    if default_safety is not None:
        target = default_safety
    condition=conditions.get(p['id'])
    view=basis[6] if len(basis)>6 else None
    supplier_id=view.primary(p['id']) if view else condition.supplier_id if condition else parameters.supplier_id if parameters else None
    supplier=suppliers.get(supplier_id)
    resolved=view.resolve(p['id'],supplier_id) if view and supplier else None
    current=bool(supplier and (resolved is not None or condition and condition.sku_version==p['version'] and condition.supplier_version==supplier.version))
    if parameters and (not current or parameters.supplier_id!=supplier_id):parameters=None
    actual_lead=resolved['lead_days'] if resolved else condition.lead_days if current and condition else None
    if actual_lead is None:
        actual_lead = evidence.get('default_lead')
    actual_moq=resolved['moq'] if resolved else condition.moq if current and condition else None
    pack=resolved['pack_size'] if resolved else condition.pack_units if current and condition else None
    missing_parameters=[]
    if not current:missing_parameters.append('supplier')
    for key,value in [('lead_days',actual_lead),('moq',actual_moq),('pack_units',pack)]:
        if value is None:missing_parameters.append(key)
    if resolved and resolved['state'] in {'conflict','blocked','review'}:missing_parameters.append('conditions_review')
    if parameters:
        for key in ('shelf_life_days','safety_days'):
            if getattr(parameters,key) is None and (key != 'safety_days' or default_safety is None):missing_parameters.append(key)
        if parameters.safety_days is not None:target=parameters.safety_days
    # The S1 lead can inform stock planning without completing supplier terms.
    lead = actual_lead if actual_lead is not None else rule_lead or None
    moq=actual_moq
    threshold=target+(lead or 0)
    # Compare like-for-like sales and stock. Name excluded accounts separately.
    planning_channels=p.get('account_channels') or p['channels']
    usable={k:c for k,c in planning_channels.items() if c['sales_complete'] and c['stock'] is not None and c.get('units') is not None and c.get('stock_fresh',True)}
    excluded = {key: channel for key, channel in planning_channels.items() if key not in usable}
    # Direct sales and sales in kits can refer to the same account.
    excluded_accounts = {channel.get('account_id') or key: {
        'provider': channel.get('provider', key), 'label': channel.get('account'),
    } for key, channel in excluded.items()}
    def source_label(key):
        channel=planning_channels[key];provider=channel.get('provider',key)
        multiple=sum(c.get('provider',k)==provider for k,c in planning_channels.items())>1
        return provider.upper()+(' / '+channel.get('account',key[:8]) if multiple else '')
    missing=sorted(source_label(key) for key in excluded)
    units=sum(c['units'] for c in usable.values());stock=sum(c['stock'] for c in usable.values()) if usable else None
    covers = supply_cover(usable, velocity_days)
    limiting_key = min(covers, key=covers.__getitem__) if covers else None
    days = (Decimal(stock) * velocity_days / Decimal(units)).quantize(Decimal('.1')) if units and p['unit_factor_confirmed'] else None
    def card_cover(key):
        channel = usable[key]
        return {'provider': channel.get('provider', key), 'account': channel.get('account'),
                'bundle': bool(channel.get('bundle_component')), 'card': channel.get('bundle_name', p['name']),
                'stock': channel['stock'], 'sold': channel['units'], 'period_days': velocity_days,
                'days': str(covers[key].quantize(Decimal('.1')))}
    cover = card_cover(limiting_key) if limiting_key is not None and days is not None else None
    shipment_shortages = [card_cover(key) for key in covers if usable[key]['stock'] == 0] if days is not None else []
    enough = days is not None and not missing and stock * velocity_days >= units * threshold
    reason=None
    # Loaded sales show none and the stock reports list no rows: the marketplaces
    # list only products with stock, so this is a product that stopped, not a gap.
    idle=bool(planning_channels) and p.get('unit_factor_confirmed',False) and all(c['sales_complete'] and c.get('units') is not None and c['stock'] is not None and not c['units'] and not c['stock'] for c in planning_channels.values())
    if idle:reason=f'Не продавался {days_word(velocity_days)}, на складах площадок нет — закажите, если товар ещё нужен, или уберите в архив'
    elif not p['unit_factor_confirmed']:reason='Подтвердите единицы продажи и упаковки'
    elif not usable:reason='Обновите источник продаж и остатков: данные отсутствуют, неполны или устарели'
    elif not units:reason=f'Нет продаж за период ({velocity_days} дн.)'
    needed=None
    if enough and not missing_parameters:
        needed = 0
    elif not reason and not missing_parameters:
        raw = max(Decimal(0), Decimal(units) * threshold / velocity_days - Decimal(stock))
        needed=int((max(raw,Decimal(moq))/pack).to_integral_value(rounding=ROUND_CEILING))*pack if raw>0 else 0
    if len(basis)<6 and parameters and needed and parameters.shelf_life_days is not None and units and Decimal(stock or 0)+needed>Decimal(units)*parameters.shelf_life_days/velocity_days:
        reason='MOQ и запас превышают прогноз продаж до окончания срока годности';needed=None
    line={**{k:p[k] for k in ('id','code','name','version')},'stock':stock,'days_stock':str(days) if days is not None else None,'cover':cover,
        'cover_period_days': velocity_days, 'shipment_shortages': shipment_shortages,
        'excluded_accounts': list(excluded_accounts.values()) if usable else [],
        'quantity':needed,'estimate_quantity':needed,
        'parameter_version':parameters.version if parameters else None,
        'parameters_complete':not missing_parameters,'missing_parameters':missing_parameters,
        'conditions':resolved,'conditions_fingerprint':resolved['fingerprint'] if resolved else None,
        'reason':reason or (resolved['reason'] if resolved and resolved['reason'] else 'Сверьте актуального поставщика и параметры закупки' if missing_parameters else None),
        'note':'Без учёта '+', '.join(missing)+': нет данных' if missing and usable else None,'supplier_id':supplier.id if current else None,'supplier_name':supplier.name if current else None,'supplier_version':supplier.version if current else None,'lead_days':lead,'moq':actual_moq,'pack_size':pack if current else None,
        'enough':enough and not missing_parameters,'idle':idle,'units_30':units if usable else None,'target_days':target,'primary_outdated':bool(condition and (not supplier or not current or view and view.binding_state(condition)!='current'))}
    if len(basis)>5 and p['id'] in basis[5]:
        from ..services.replenishment import project
        return project(line,p,evidence,parameters,money_visible='quotes' in evidence and evidence.get('money_visible',False))
    return line


def supply_inputs(db, user):
    start, end = supply_period(db, user)
    catalog = read.products(db, user, start, end, limit=1000)
    basis=supply_basis(db,user)
    from ..services.replenishment import explode_bundles
    return (start, end), basis, catalog['total'], explode_bundles(db, user, catalog['items'], basis[5])


@router.get('/supply/recommendations')
def recommendations(user=Depends(require('procurement.read')),db=Depends(db_session)):
    (_, end), basis, total, products = supply_inputs(db, user)
    items = [supply_line(product, basis) for product in products]
    return {'items':items,'total':total,'has_more':total>len(items),'as_of':str(end),
        'suppliers':[{'id':s.id,'name':s.name,'version':s.version,'moq':s.moq,'pack_size':s.pack_size,'lead_days':s.lead_days} for s in basis[1].values()]}


class OrderLine(BaseModel):
    sku_id:str
    sku_version:int=Field(ge=1)
    supplier_id:str
    supplier_version:int=Field(ge=1)
    parameter_version:int|None=Field(default=None,ge=1)
    quantity:int=Field(ge=1,le=10000000)
    unit_cost:Decimal=Field(gt=0,max_digits=18,decimal_places=2)
    expected_on:date
    recommendation_hash:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')
    conditions_fingerprint:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')


class OrderBatch(BaseModel):
    idempotency_key:UUID
    items:list[OrderLine]=Field(min_length=1,max_length=50)


def order_preview(body:OrderBatch,user=Depends(require('procurement.order.write')),db=Depends(db_session)):
    return validate_orders(body,user,db)


def validate_orders(body,user,db):
    from decimal import Decimal
    from ..supplier_sku_models import SKUProcurementParameter
    if len({(line.supplier_id,line.sku_id) for line in body.items})!=len(body.items):raise HTTPException(422,'Повтор товара у одного поставщика')
    lines=[];total=Decimal(0)
    guarded=any(line.recommendation_hash for line in body.items)
    if guarded:
        # Lock in a stable order before reading the pipeline. Another batch for
        # this SKU must observe the newly created draft after waiting here.
        list(db.scalars(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id.in_([line.sku_id for line in body.items])).order_by(SKU.id).with_for_update()))
        list(db.scalars(select(Supplier).where(Supplier.tenant_id==user['tenant_id'],Supplier.id.in_([line.supplier_id for line in body.items])).order_by(Supplier.id).with_for_update()))
        _, basis, _, products = supply_inputs(db, user)
        current={p['id']:supply_line(p,basis) for p in products}
    for line in body.items:
        sku=db.scalar(select(SKU).where(SKU.id==line.sku_id,SKU.tenant_id==user['tenant_id'],SKU.status=='active').with_for_update())
        supplier=db.scalar(select(Supplier).where(Supplier.id==line.supplier_id,Supplier.tenant_id==user['tenant_id'],Supplier.status!='blocked').with_for_update())
        if not sku or not supplier:raise HTTPException(404,'Товар или поставщик недоступен')
        if sku.version!=line.sku_version or supplier.version!=line.supplier_version:raise HTTPException(409,'Товар или условия поставщика изменились. Обновите заказ')
        from ..services.replenishment import is_kit
        if is_kit(db,user['tenant_id'],sku.id):
            raise HTTPException(422,'Наборы не закупаются: закажите составляющие')
        if line.recommendation_hash:
            recommendation=current.get(sku.id)
            if not recommendation or recommendation.get('recommendation_hash')!=line.recommendation_hash:
                raise HTTPException(409,'Запас, поставки или условия изменились. Обновите рекомендацию')
            if recommendation['quantity'] is None or recommendation['quantity']<=0:
                raise HTTPException(409,recommendation['reason'] or 'Новый заказ больше не требуется')
        from ..services import procurement_conditions as purchasing
        condition_basis=purchasing.locked(db,user['tenant_id'],sku.id,supplier.id,read.period()[1])
        purchasing.check_expected(condition_basis,line.conditions_fingerprint)
        parameter=db.scalar(select(SKUProcurementParameter).where(SKUProcurementParameter.tenant_id==user['tenant_id'],SKUProcurementParameter.sku_id==sku.id,SKUProcurementParameter.supplier_id==supplier.id,SKUProcurementParameter.effective_on<=read.period()[1]))
        if parameter and line.parameter_version!=parameter.version:raise HTTPException(409,'Параметры закупки изменились; обновите рекомендацию')
        purchasing.validate_quantity(condition_basis,line.quantity,require_complete=True)
        if line.recommendation_hash and parameter and parameter.shelf_life_days is not None:
            pipeline=current[sku.id]['pipeline'];daily=sum((Decimal(c['daily']) for c in pipeline['channels']),Decimal(0))
            if daily and Decimal(pipeline['available_for_horizon'])+pipeline['incoming']+line.quantity>daily*parameter.shelf_life_days:
                raise HTTPException(422,'Количество превышает спрос до окончания срока годности')
        if line.expected_on<read.period()[1]:raise HTTPException(422,'Дата поставки не может быть в прошлом')
        amount=line.unit_cost*line.quantity;total+=amount
        lines.append({'sku_id':sku.id,'sku':sku.name,'supplier':supplier.name,'quantity':line.quantity,'unit_cost':str(line.unit_cost),'amount':str(amount),'expected_on':str(line.expected_on),'before':None,'after':'draft','conditions_basis':condition_basis,
            **({'recommendation_hash':line.recommendation_hash,'pipeline':current[sku.id]['pipeline'],'funding_basis':current[sku.id].get('funding')} if line.recommendation_hash else {})})
    return {'items':lines,'total':str(total),'author':user['id'],'idempotency_key':str(body.idempotency_key),'requires_approval':True,'external_writes':0}


def create_orders(body:OrderBatch,user=Depends(require('procurement.order.write')),db=Depends(db_session)):
    from ..workspace_v2_models import WorkspaceOrderBatch
    from ..services.core_field_provenance import digest
    from ..services.catalog_code_reservation import writer_lease
    from ..services.operations import exception_task,emit
    writer_lease(db)
    key=str(body.idempotency_key);fingerprint=digest({'author':user['id'],'body':body.model_dump(mode='json')})
    previous=db.scalar(select(WorkspaceOrderBatch).where(WorkspaceOrderBatch.tenant_id==user['tenant_id'],WorkspaceOrderBatch.idempotency_key==key))
    if previous:
        if previous.request_hash!=fingerprint:raise HTTPException(409,'Ключ уже использован для другого заказа')
        return {**previous.result,'unchanged':True}
    preview=validate_orders(body,user,db);orders=[]
    from ..services.committee_launch import plan_for_sku
    for line in sorted(body.items, key=lambda item: item.sku_id):
        plan_for_sku(db, user, line.sku_id, 'before_purchase', order=line)
    for index,line in enumerate(body.items):
        row=PurchaseOrder(conditions_basis=preview['items'][index]['conditions_basis'],tenant_id=user['tenant_id'],supplier_id=line.supplier_id,sku_id=line.sku_id,quantity=line.quantity,unit_cost=line.unit_cost,expected_on=line.expected_on,note='Пополнение по рекомендациям')
        db.add(row);db.flush()
        exception_task(db,user['tenant_id'],'purchase_order_approve',row.id,'Согласовать заказ поставщику на '+str(line.unit_cost*line.quantity)+' ₽','head')
        emit(db,user['tenant_id'],'purchase_order.created',{'order_id':row.id})
        log(db,user,'purchase.created',{'id':row.id,'batch_key':key,**line.model_dump(mode='json')})
        orders.append({'id':row.id,'supplier_id':row.supplier_id,'sku_id':row.sku_id,'status':row.status})
    result={'orders':orders,'preview':preview,'external_writes':0}
    db.add(WorkspaceOrderBatch(tenant_id=user['tenant_id'],idempotency_key=key,request_hash=fingerprint,author=user['id'],result=result))
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Заказ уже обрабатывается. Повторите с тем же ключом')
    return {**result,'unchanged':False}
