"""Minimal bounded procurement projections; no mutations or stock recalculation."""
from ..security import effective_roles
import json
from datetime import date
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, func, cast, String
from sqlalchemy.orm import load_only
from ..models import SKU, now
from ..security import permissions
from ..workspace_models import PurchaseOrder, Receipt, Supplier, InventoryIssue

ORDER_FIELDS=('id','tenant_id','created_at','supplier_id','sku_id','quantity','expected_on','status','version')
LOT_FIELDS=('id','tenant_id','created_at','order_id','received','defective','remaining','expires_on','lot','version','quarantined')
ISSUE_FIELDS=('id','tenant_id','created_at','reference','sku_id','quantity')
MAX_ALLOCATIONS=1000
MAX_JSON_BYTES=2*1024*1024

def costs(user):
    return 'finance.read' in permissions(user) or 'buyer' in effective_roles(user)

def query(model, fields, user, extra=()):
    return select(model).options(load_only(*(getattr(model,key) for key in (*fields,*extra)),raiseload=True)).where(model.tenant_id==user['tenant_id'])

def order_query(user, detail=False):
    return query(PurchaseOrder,ORDER_FIELDS,user,tuple(['unit_cost'] if costs(user) else [])+tuple(['note'] if detail else []))

def lot_query(user, detail=False):
    return query(Receipt,LOT_FIELDS,user,('note','quarantine_reason') if detail else ())

def issue_query(user, detail=False):
    return query(InventoryIssue,ISSUE_FIELDS,user,('purpose',) if detail else ())

def labels(db,user,sku_ids,supplier_ids=()):
    skus={row.id:row for row in db.execute(select(SKU.id,SKU.code,SKU.name).where(SKU.tenant_id==user['tenant_id'],SKU.id.in_(sku_ids)))} if sku_ids else {}
    suppliers=dict(db.execute(select(Supplier.id,Supplier.name).where(Supplier.tenant_id==user['tenant_id'],Supplier.id.in_(supplier_ids))).all()) if supplier_ids else {}
    return skus,suppliers

def orders(db,user,rows,detail=False):
    if not rows:return []
    skus,suppliers=labels(db,user,{r.sku_id for r in rows},{r.supplier_id for r in rows})
    accepted=dict(db.execute(select(Receipt.order_id,func.sum(Receipt.received)).where(Receipt.tenant_id==user['tenant_id'],Receipt.order_id.in_([r.id for r in rows])).group_by(Receipt.order_id)).all())
    result=[]
    for row in rows:
        sku=skus.get(row.sku_id);count=accepted.get(row.id,0)
        item={key:getattr(row,key) for key in ORDER_FIELDS if key!='tenant_id'}
        item.update(sku_code=sku.code if sku else None,sku_name=sku.name if sku else None,supplier_name=suppliers.get(row.supplier_id),parent_links_complete=sku is not None and row.supplier_id in suppliers,accepted=count,outstanding=max(0,row.quantity-count),basis='registered_receipt_gross_units')
        if costs(user):item.update(unit_cost=str(row.unit_cost),total=str((Decimal(row.quantity)*row.unit_cost).quantize(Decimal('0.01'))))
        if detail:item['note']=row.note
        result.append(item)
    return result

def lots(db,user,rows,detail=False):
    if not rows:return []
    parents={r.id:r for r in db.execute(select(PurchaseOrder.id,PurchaseOrder.sku_id,PurchaseOrder.supplier_id).where(PurchaseOrder.tenant_id==user['tenant_id'],PurchaseOrder.id.in_({r.order_id for r in rows})))}
    skus,suppliers=labels(db,user,{r.sku_id for r in parents.values()},{r.supplier_id for r in parents.values()})
    day=now().date();result=[]
    for row in rows:
        order=parents.get(row.order_id);sku=skus.get(order.sku_id) if order else None
        item={key:getattr(row,key) for key in LOT_FIELDS if key!='tenant_id'}
        item.update(sku_id=order.sku_id if order else None,sku_code=sku.code if sku else None,sku_name=sku.name if sku else None,supplier_name=suppliers.get(order.supplier_id) if order else None,parent_links_complete=order is not None and sku is not None and order.supplier_id in suppliers,expired=row.expires_on<=day,usable=row.remaining>0 and row.expires_on>day and not row.quarantined,expiry_guard_date=day,expiry_guard_timezone='UTC',basis='registered_receipt_remaining_not_physical_inventory')
        if detail:item.update(note=row.note,quarantine_reason=row.quarantine_reason)
        result.append(item)
    return result

def issues(db,user,rows,detail=False):
    skus,_=labels(db,user,{r.sku_id for r in rows});result=[]
    for row in rows:
        sku=skus.get(row.sku_id)
        item={key:getattr(row,key) for key in ISSUE_FIELDS if key!='tenant_id'}
        item.update(sku_code=sku.code if sku else None,sku_name=sku.name if sku else None,parent_links_complete=sku is not None,basis='registered_inventory_issue')
        if detail:item['purpose']=row.purpose
        result.append(item)
    return result

def owned(db,user,model,identity,statement):
    row=db.scalar(statement.where(model.id==identity))
    if row is None:raise HTTPException(404,'Запись не найдена')
    return row

def allocation_detail(db,user,row):
    # Check encoded size in SQL before materializing legacy JSON into Python.
    size=db.scalar(select(func.length(cast(InventoryIssue.allocations,String))).where(InventoryIssue.tenant_id==user['tenant_id'],InventoryIssue.id==row.id))
    if size is None or size>MAX_JSON_BYTES:raise HTTPException(422,'Источники распределения отсутствуют или превышают предел; частичная выдача запрещена')
    data=db.scalar(select(InventoryIssue.allocations).where(InventoryIssue.tenant_id==user['tenant_id'],InventoryIssue.id==row.id))
    try:byte_count=len(json.dumps(data,ensure_ascii=False).encode('utf-8'))
    except (UnicodeError,ValueError,TypeError):raise HTTPException(422,'Кодировка распределения не подтверждена') from None
    if not isinstance(data,list) or len(data)>MAX_ALLOCATIONS or byte_count>MAX_JSON_BYTES:raise HTTPException(422,'Распределение превышает предел или не подтверждено; частичная выдача запрещена')
    for item in data:
        if not isinstance(item,dict) or set(item)!={'receipt_id','lot','expires_on','quantity'} or not isinstance(item['receipt_id'],str) or not 1<=len(item['receipt_id'])<=128 or type(item['quantity']) is not int or not 1<=item['quantity']<=10000000 or not isinstance(item['lot'],str) or len(item['lot'])>120 or not isinstance(item['expires_on'],str) or len(item['expires_on'])>10:
            raise HTTPException(422,'Структура распределения не подтверждена')
    try:
        for item in data:date.fromisoformat(item['expires_on'])
    except ValueError:
        raise HTTPException(422,'Дата распределения не подтверждена') from None
    if len({item['receipt_id'] for item in data})!=len(data) or sum(item['quantity'] for item in data)!=row.quantity:
        raise HTTPException(422,'Количество распределения не соответствует зарегистрированному отпуску')
    valid=set(db.scalars(select(Receipt.id).join(PurchaseOrder,PurchaseOrder.id==Receipt.order_id).where(Receipt.tenant_id==user['tenant_id'],PurchaseOrder.tenant_id==user['tenant_id'],PurchaseOrder.sku_id==row.sku_id,PurchaseOrder.sku_id.in_(select(SKU.id).where(SKU.tenant_id==user['tenant_id'])),Receipt.id.in_([item['receipt_id'] for item in data])))) if data else set()
    return [{**item,'source_available':True} if item['receipt_id'] in valid else {'receipt_id':None,'lot':None,'expires_on':None,'quantity':item['quantity'],'source_available':False} for item in data]
