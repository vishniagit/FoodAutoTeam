"""Exact cent allocation with explicit registered gross receipt bases."""
from decimal import Decimal
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import load_only

from ..allocation_models import LotChargeAllocation
from ..cost_models import LotCost
from ..models import SKU
from ..workspace_models import PurchaseOrder, Receipt, Supplier
from .audit import log
from .operations import emit
from .lot_costs import calculate as calculate_lot
from .sku_matrix import digest

MAX_CENTS=999999999999999999
POLICY='allocation_evidence_only_no_lot_cost_or_ledger_write'
VERSION=1


def cents(value):
    if isinstance(value,(float,bool)):raise HTTPException(422,'Нужна точная десятичная сумма')
    try:money=Decimal(value)
    except (ValueError,TypeError,ArithmeticError):raise HTTPException(422,'Некорректная сумма') from None
    if not money.is_finite() or money<0 or money>Decimal(MAX_CENTS)/100 or money*100!=(money*100).to_integral_value():
        raise HTTPException(422,'Сумма должна быть конечной, неотрицательной и точной до копейки')
    return int(money*100)


def amount(value):return f'{value//100}.{value%100:02d}'


def calculate(bases,charges):
    """Integer division/remainders avoid Decimal context rounding of ratios."""
    if not 2<=len(bases)<=50 or len({basis['receipt_id'] for basis in bases})!=len(bases):
        raise HTTPException(422,'Нужны 2–50 разных партий')
    if not 1<=len(charges)<=50 or len({charge['charge_id'] for charge in charges})!=len(charges):
        raise HTTPException(422,'Нужны 1–50 расходов с уникальными ID')
    bases=sorted(bases,key=lambda row:row['receipt_id'])
    purchase={};extras={row['receipt_id']:0 for row in bases}
    allocated={row['receipt_id']:[] for row in bases};results=[]
    for basis in bases:
        quantity=basis['received']
        if type(quantity) is not int or not 1<=quantity<=10000000 or not 0<=basis['defective']<=quantity:
            raise HTTPException(422,'Некорректное количество партии')
        purchase[basis['receipt_id']]=quantity*cents(basis['unit_purchase_cost'])
    for charge in sorted(charges,key=lambda row:row['charge_id']):
        total=cents(charge['amount']);method=charge['method']
        if method not in {'quantity','purchase_value','manual_weight'}:raise HTTPException(422,'Неизвестная база распределения')
        if method=='manual_weight':
            weights=[]
            for row in bases:
                if isinstance(row.get('weight_kg'),(float,bool)):raise HTTPException(422,'Нужна точная десятичная масса')
                try:weight=Decimal(row.get('weight_kg') or '0')
                except ArithmeticError:raise HTTPException(422,'Некорректная объявленная масса') from None
                if not weight.is_finite() or not 0<weight<=Decimal('999999999999.999999') or weight*1000000!=(weight*1000000).to_integral_value() or len((row.get('weight_source_ref') or '').strip())<3:
                    raise HTTPException(422,'Нужны положительная масса и явный источник для каждой партии')
                weights.append(int(weight*1000000))
        else:
            weights=[row['received'] if method=='quantity' else purchase[row['receipt_id']] for row in bases]
        denominator=sum(weights)
        if denominator<=0:raise HTTPException(422,'Нулевая известная закупочная стоимость: база распределения не определена')
        pairs=[divmod(total*weight,denominator) for weight in weights]
        shares=[pair[0] for pair in pairs]
        leftover=total-sum(shares)
        order=sorted(range(len(bases)),key=lambda index:(-pairs[index][1],bases[index]['receipt_id']))
        for index in order[:leftover]:shares[index]+=1
        rows=[]
        for basis,weight,share in zip(bases,weights,shares,strict=True):
            identity=basis['receipt_id'];extras[identity]+=share
            allocated[identity].append({'kind':charge['kind'],'amount':amount(share),'source_ref':charge['source_ref']})
            rows.append({'receipt_id':identity,'basis_weight':str(weight),'amount':amount(share)})
        assert sum(shares)==total
        results.append({**charge,'amount':amount(total),'basis_total':str(denominator),
            'basis_unit':{'quantity':'received_units_including_defective','purchase_value':'purchase_value_kopecks','manual_weight':'manual_declared_milligrams'}[method],
            'shares':rows,'conserved':True})
    total_purchase=sum(purchase.values());total_extra=sum(extras.values())
    if total_purchase+total_extra>MAX_CENTS:raise HTTPException(422,'Общий итог выходит за денежный диапазон')
    lots=[]
    for basis in bases:
        identity=basis['receipt_id']
        result=calculate_lot(basis,allocated[identity])
        lots.append({'receipt_id':identity,'purchase_cost':amount(purchase[identity]),
            'additional_cost':amount(extras[identity]),'total_cost':amount(purchase[identity]+extras[identity]),
            'unit_calculation':result})
    return {'charges':results,'lots':lots,'totals':{'purchase_cost':amount(total_purchase),
        'additional_cost':amount(total_extra),'total_cost':amount(total_purchase+total_extra)},
        'rounding':'largest_remainder_per_charge_tie_receipt_id_ascending',
        'stock_basis':'gross_received_including_defective_not_remaining_or_available_stock'}


def input_data(body):
    return {'receipts':sorted([{**row.model_dump(mode='json'),'weight_kg':format(row.weight_kg,'.6f') if row.weight_kg is not None else None} for row in body.receipts],key=lambda row:row['receipt_id']),
        'charges':sorted([{**row.model_dump(mode='json'),'amount':amount(cents(row.amount))} for row in body.charges],key=lambda row:row['charge_id']),
        'currency':body.currency,'effective_on':body.effective_on.isoformat(),
        'base_cost_source':body.base_cost_source,'note':body.note}


def source_bases(db,tenant,selections,lock=False):
    identities=sorted(row.receipt_id for row in selections)
    initial=db.scalars(select(Receipt).options(load_only(Receipt.id,Receipt.order_id,raiseload=True))
        .where(Receipt.tenant_id==tenant,Receipt.id.in_(identities)).order_by(Receipt.id)
        .execution_options(populate_existing=True)).all()
    if len(initial)!=len(identities):raise HTTPException(404,'Партия не найдена в вашей организации')
    order_ids=sorted({row.order_id for row in initial})
    # Global order -> SKU -> receipt locks match procurement and SKU -> receipt evidence.
    # Supplier display labels remain informational reads, never supplier write locks.
    oq=select(PurchaseOrder).options(load_only(PurchaseOrder.id,PurchaseOrder.version,PurchaseOrder.sku_id,
        PurchaseOrder.supplier_id,PurchaseOrder.unit_cost,raiseload=True)).where(PurchaseOrder.tenant_id==tenant,
        PurchaseOrder.id.in_(order_ids)).order_by(PurchaseOrder.id).execution_options(populate_existing=True)
    rq=select(Receipt).options(load_only(Receipt.id,Receipt.order_id,Receipt.version,Receipt.lot,
        Receipt.received,Receipt.defective,raiseload=True)).where(Receipt.tenant_id==tenant,
        Receipt.id.in_(identities)).order_by(Receipt.id).execution_options(populate_existing=True)
    if lock:oq=oq.with_for_update();rq=rq.with_for_update()
    orders={row.id:row for row in db.scalars(oq)}
    if len(orders)!=len(order_ids):raise HTTPException(404,'Заказ партии не найден')
    sq=select(SKU).options(load_only(SKU.id,SKU.code,SKU.name,raiseload=True)).where(SKU.tenant_id==tenant,
        SKU.id.in_({row.sku_id for row in orders.values()})).order_by(SKU.id).execution_options(populate_existing=True)
    pq=select(Supplier).options(load_only(Supplier.id,Supplier.name,raiseload=True)).where(Supplier.tenant_id==tenant,
        Supplier.id.in_({row.supplier_id for row in orders.values()})).order_by(Supplier.id).execution_options(populate_existing=True)
    if lock:sq=sq.with_for_update()
    skus={row.id:row for row in db.scalars(sq)}
    initial_orders={row.id:row.order_id for row in initial}
    receipts=db.scalars(rq).all()
    if len(receipts)!=len(identities) or any(row.order_id!=initial_orders[row.id] for row in receipts):
        raise HTTPException(409,'Связь партии с заказом изменилась; повторите предпросмотр')
    suppliers={row.id:row for row in db.scalars(pq)}
    expected={row.receipt_id:row for row in selections};bases=[]
    for receipt in receipts:
        order=orders[receipt.order_id]
        if order.sku_id not in skus or order.supplier_id not in suppliers:raise HTTPException(404,'Связанный товар/поставщик не найден')
        wanted=expected[receipt.id]
        if receipt.version!=wanted.receipt_version or order.version!=wanted.order_version:
            raise HTTPException(409,'Партия или заказ изменились; повторите предпросмотр')
        bases.append({'receipt_id':receipt.id,'receipt_version':receipt.version,'lot':receipt.lot,
            'order_id':order.id,'order_version':order.version,'sku_id':order.sku_id,'sku_code':skus[order.sku_id].code,
            'sku_name':skus[order.sku_id].name,'supplier_id':order.supplier_id,'supplier_name':suppliers[order.supplier_id].name,
            'received':receipt.received,'defective':receipt.defective,'unit_purchase_cost':str(order.unit_cost),
            'currency':'RUB','allocation_basis':'received_units_including_defective',
            'weight_kg':format(wanted.weight_kg,'.6f') if wanted.weight_kg is not None else None,
            'weight_source_ref':wanted.weight_source_ref,'weight_verification':'manual_declared_not_externally_verified'})
    cq=select(LotCost).options(load_only(LotCost.id,LotCost.receipt_id,LotCost.status,LotCost.version,LotCost.total_cost,raiseload=True))
    cq=cq.where(LotCost.tenant_id==tenant,LotCost.receipt_id.in_(identities)).order_by(LotCost.id).execution_options(populate_existing=True)
    # Informational overlap snapshot only: cost finalization locks cost -> order.
    # Locking cost after our order locks would deadlock; it is not a posting basis.
    costs=[{'id':row.id,'receipt_id':row.receipt_id,'status':row.status,'version':row.version,'total_cost':str(row.total_cost)} for row in db.scalars(cq)]
    return bases,costs


def preview(db,user,body,lock=False):
    data=input_data(body)
    bases,costs=source_bases(db,user['tenant_id'],body.receipts,lock=lock)
    result=calculate(bases,data['charges'])
    captured={'input':data,'bases':bases,'existing_lot_costs':costs,'result':result,'calculation_version':VERSION}
    return {'preview_hash':digest(captured),'bases':bases,'charges':data['charges'],'result':result,
        'existing_lot_costs':costs,'possible_double_sourcing':bool(costs),'posting_policy':POLICY,
        'calculation_version':VERSION}


def persist(db,user,body):
    request_hash=digest({**input_data(body),'preview_hash':body.preview_hash})
    existing=db.scalar(select(LotChargeAllocation).where(LotChargeAllocation.tenant_id==user['tenant_id'],
        LotChargeAllocation.idempotency_key==body.idempotency_key))
    if existing:
        if existing.request_hash!=request_hash:raise HTTPException(409,'Ключ сохранения использован для другого расчёта')
        return existing,True
    if db.get_bind().dialect.name=='sqlite':
        # Start the actual write transaction before source reads; touch no evidence.
        db.execute(text('UPDATE receipts SET id=id WHERE 0=1'))
    captured=preview(db,user,body,lock=True)
    if captured['preview_hash']!=body.preview_hash:raise HTTPException(409,'База/источник изменились; повторите предпросмотр')
    totals=captured['result']['totals']
    row=LotChargeAllocation(id=str(uuid4()),tenant_id=user['tenant_id'],actor=user['id'],
        effective_on=body.effective_on,currency=body.currency,base_cost_source=body.base_cost_source,note=body.note,
        bases=captured['bases'],charges=captured['charges'],result=captured['result'],existing_lot_costs=captured['existing_lot_costs'],
        calculation_version=VERSION,receipt_count=len(body.receipts),charge_count=len(body.charges),
        total_purchase_cost=Decimal(totals['purchase_cost']),total_additional_cost=Decimal(totals['additional_cost']),
        total_cost=Decimal(totals['total_cost']),preview_hash=body.preview_hash,request_hash=request_hash,idempotency_key=body.idempotency_key)
    db.add(row);db.flush()
    log(db,user,'lot_allocation.recorded',{'allocation_id':row.id,'preview_hash':row.preview_hash,
        'receipt_count':row.receipt_count,'charge_count':row.charge_count,'posting_policy':POLICY})
    emit(db,user['tenant_id'],'lot_allocation.recorded',{'allocation_id':row.id})
    return row,False


def current_basis(db,tenant,bases):
    identities=[row['receipt_id'] for row in bases]
    receipts={row.id:row for row in db.scalars(select(Receipt).options(load_only(Receipt.id,Receipt.order_id,Receipt.version,Receipt.received,Receipt.defective,raiseload=True)).where(Receipt.tenant_id==tenant,Receipt.id.in_(identities)))}
    orders={row.id:row for row in db.scalars(select(PurchaseOrder).options(load_only(PurchaseOrder.id,PurchaseOrder.version,PurchaseOrder.sku_id,PurchaseOrder.supplier_id,PurchaseOrder.unit_cost,raiseload=True)).where(PurchaseOrder.tenant_id==tenant,PurchaseOrder.id.in_({row['order_id'] for row in bases})))}
    sku_ids=set(db.scalars(select(SKU.id).where(SKU.tenant_id==tenant,SKU.id.in_({row['sku_id'] for row in bases}))))
    supplier_ids=set(db.scalars(select(Supplier.id).where(Supplier.tenant_id==tenant,Supplier.id.in_({row['supplier_id'] for row in bases}))))
    checks=[]
    for basis in bases:
        receipt=receipts.get(basis['receipt_id']);order=orders.get(basis['order_id'])
        valid=bool(receipt and order and basis['sku_id'] in sku_ids and basis['supplier_id'] in supplier_ids and receipt.order_id==order.id and receipt.version==basis['receipt_version']
            and order.version==basis['order_version'] and receipt.received==basis['received'] and receipt.defective==basis['defective']
            and str(order.unit_cost)==basis['unit_purchase_cost'] and order.sku_id==basis['sku_id'] and order.supplier_id==basis['supplier_id'])
        checks.append({'receipt_id':basis['receipt_id'],'current':valid})
    return {'all_current':all(row['current'] for row in checks),'receipts':checks}


def present(db,user,row):
    return {**{key:getattr(row,key) for key in ('id','actor','created_at','effective_on','currency','base_cost_source','note','bases','charges','result','existing_lot_costs','calculation_version','preview_hash')},
        'posting_policy':POLICY,'possible_double_sourcing':bool(row.existing_lot_costs),
        'basis_current':current_basis(db,user['tenant_id'],row.bases)}
