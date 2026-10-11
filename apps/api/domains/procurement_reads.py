"""Additive bounded operational reads; legacy procurement writes are unchanged."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy import select
from ..models import SKU, now
from ..workspace_models import PurchaseOrder, Receipt, InventoryIssue, Supplier
from ..security import require, db_session
from ..services import procurement_reads as service
from ..services.search import contains_text
from .paged_lists import page, clean_search
router=APIRouter(tags=['procurement-read'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]
Limit=Annotated[int,Query(ge=1,le=100)]
Bookmark=Annotated[str|None,Query(max_length=2048)]
Search=Annotated[str|None,Query(min_length=1,max_length=120)]
FilterID=Annotated[str|None,Query(min_length=1,max_length=100)]

def sku_matches(db,user,q):
    return select(SKU.id).where(SKU.tenant_id==user['tenant_id'],contains_text(db,(SKU.code,SKU.name),q))

@router.get('/purchase-orders-page')
def orders(response:Response,limit:Limit=25,cursor:Bookmark=None,q:Search=None,status:Literal['draft','approved','in_transit','received','cancelled']|None=None,sku_id:FilterID=None,supplier_id:FilterID=None,user=Depends(require('procurement.read')),db=Depends(db_session)):
    q=clean_search(q);query=service.order_query(user)
    if q:query=query.where(contains_text(db,(PurchaseOrder.id,),q)|PurchaseOrder.sku_id.in_(sku_matches(db,user,q))|PurchaseOrder.supplier_id.in_(select(Supplier.id).where(Supplier.tenant_id==user['tenant_id'],contains_text(db,(Supplier.name,),q))))
    for column,value in [(PurchaseOrder.status,status),(PurchaseOrder.sku_id,sku_id),(PurchaseOrder.supplier_id,supplier_id)]:
        if value is not None:query=query.where(column==value)
    return page(db,user,'procurement-orders',query,PurchaseOrder,{'q':q,'status':status,'sku_id':sku_id,'supplier_id':supplier_id},limit,cursor,lambda rows:service.orders(db,user,rows),response)

@router.get('/inventory/lots-page')
def lots(response:Response,limit:Limit=25,cursor:Bookmark=None,q:Search=None,state:Literal['usable','expired','quarantined','depleted']|None=None,sku_id:FilterID=None,order_id:FilterID=None,user=Depends(require('procurement.read')),db=Depends(db_session)):
    q=clean_search(q);query=service.lot_query(user);day=now().date()
    if q:query=query.where(contains_text(db,(Receipt.lot,),q)|Receipt.order_id.in_(select(PurchaseOrder.id).where(PurchaseOrder.tenant_id==user['tenant_id'],PurchaseOrder.sku_id.in_(sku_matches(db,user,q)))))
    if sku_id is not None:query=query.where(Receipt.order_id.in_(select(PurchaseOrder.id).where(PurchaseOrder.tenant_id==user['tenant_id'],PurchaseOrder.sku_id==sku_id)))
    if order_id is not None:query=query.where(Receipt.order_id==order_id)
    if state=='usable':query=query.where(Receipt.remaining>0,Receipt.expires_on>day,Receipt.quarantined.is_(False))
    elif state=='expired':query=query.where(Receipt.expires_on<=day)
    elif state=='quarantined':query=query.where(Receipt.quarantined.is_(True))
    elif state=='depleted':query=query.where(Receipt.remaining<=0)
    return page(db,user,'procurement-lots',query,Receipt,{'q':q,'state':state,'sku_id':sku_id,'order_id':order_id,'expiry_guard_date':str(day) if state in ('usable','expired') else None},limit,cursor,lambda rows:service.lots(db,user,rows),response)

@router.get('/inventory/issues-page')
def issues(response:Response,limit:Limit=25,cursor:Bookmark=None,q:Search=None,sku_id:FilterID=None,user=Depends(require('procurement.read')),db=Depends(db_session)):
    q=clean_search(q);query=service.issue_query(user)
    if q:query=query.where(contains_text(db,(InventoryIssue.reference,),q)|InventoryIssue.sku_id.in_(sku_matches(db,user,q)))
    if sku_id is not None:query=query.where(InventoryIssue.sku_id==sku_id)
    return page(db,user,'procurement-issues',query,InventoryIssue,{'q':q,'sku_id':sku_id},limit,cursor,lambda rows:service.issues(db,user,rows),response)

@router.get('/procurement-read/orders/{identity}')
def order(identity:Identity,response:Response,user=Depends(require('procurement.read')),db=Depends(db_session)):
    row=service.owned(db,user,PurchaseOrder,identity,service.order_query(user,True));response.headers['Cache-Control']='no-store';return service.orders(db,user,[row],True)[0]

@router.get('/procurement-read/lots/{identity}')
def lot(identity:Identity,response:Response,user=Depends(require('procurement.read')),db=Depends(db_session)):
    row=service.owned(db,user,Receipt,identity,service.lot_query(user,True));response.headers['Cache-Control']='no-store';return service.lots(db,user,[row],True)[0]

@router.get('/procurement-read/issues/{identity}')
def issue(identity:Identity,response:Response,user=Depends(require('procurement.read')),db=Depends(db_session)):
    row=service.owned(db,user,InventoryIssue,identity,service.issue_query(user,True));response.headers['Cache-Control']='no-store';return {**service.issues(db,user,[row],True)[0],'allocations':service.allocation_detail(db,user,row),'allocations_limit':service.MAX_ALLOCATIONS}
