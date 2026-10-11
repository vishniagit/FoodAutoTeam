"""Unregistered manual internal shipment routes."""
from fastapi import APIRouter,Depends,Query,Response,Path
from typing import Annotated,Literal
from sqlalchemy import select
from sqlalchemy.orm import load_only
from ..security import db_session,require
from ..shipment_models import ShipmentPlan as Plan,ShipmentEvidence as Evidence
from ..services import shipment_plans as service
from .paged_lists import page
router=APIRouter(prefix='/shipment-plans',tags=['internal-manual-shipments'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]
def reader(user=Depends(require('procurement.read'))):service.authorize(user);return user
@router.get('')
def plans(response:Response,sku_id:str|None=Query(None,max_length=100),channel:Literal['WB','Ozon']|None=None,status:Literal['planned','sent','final','cancelled']|None=None,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(reader),db=Depends(db_session)):
    query=select(Plan).where(Plan.tenant_id==user['tenant_id']).options(load_only(*(getattr(Plan,key) for key in ('id','tenant_id','sku_id','version','sku_version','channel','planned_on','planned_units','sent_units','accepted_units','accepted_final','cancelled','created_at')),raiseload=True))
    if sku_id is not None:query=query.where(Plan.sku_id==sku_id)
    if channel is not None:query=query.where(Plan.channel==channel)
    if status=='planned':query=query.where(Plan.sent_units==0,Plan.cancelled.is_(False))
    if status=='sent':query=query.where(Plan.sent_units>0,Plan.accepted_final.is_(False))
    if status=='final':query=query.where(Plan.accepted_final.is_(True))
    if status=='cancelled':query=query.where(Plan.cancelled.is_(True))
    return page(db,user,'manual-shipment-plans',query,Plan,{'sku_id':sku_id,'channel':channel,'status':status},limit,cursor,lambda rows:[service.metadata(row) for row in rows],response)
@router.post('',status_code=201)
def create(body:service.PlanInput,response:Response,user=Depends(reader),db=Depends(db_session)):
    row,unchanged=service.save(db,user,'create',body.model_dump(mode='json'));db.commit();response.headers['Cache-Control']='no-store';return {**service.present(db,user,row),'unchanged':unchanged}
@router.get('/evidence/{identity}')
def exact_evidence(identity:Identity,response:Response,user=Depends(reader),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.present(db,user,service.evidence(db,user,identity))
@router.get('/{identity}/history')
def history(identity:Identity,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(reader),db=Depends(db_session)):
    service.owned(db,user,identity)
    query=select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.plan_id==identity).options(load_only(Evidence.id,Evidence.plan_id,Evidence.version,Evidence.action,Evidence.created_at,raiseload=True))
    return page(db,user,'manual-shipment-history',query,Evidence,{'plan_id':identity},limit,cursor,lambda rows:[{k:getattr(row,k) for k in ('id','plan_id','version','action','created_at')}|{'immutable':True,'integrity_checked':False} for row in rows],response)
@router.get('/{identity}')
def exact(identity:Identity,response:Response,user=Depends(reader),db=Depends(db_session)):
    row=service.owned(db,user,identity);source=service.sku(db,user,row.sku_id);response.headers['Cache-Control']='no-store'
    return {'plan':service.data(row),'sku':source,'source_current':source['version']==row.sku_version and source['status']!='archived','manual_only':True,'marketplace_verified':False,'physical_stock_changed':False}
def write(db,user,identity,action,body,response):
    row,unchanged=service.save(db,user,action,body.model_dump(mode='json'),identity);db.commit();response.headers['Cache-Control']='no-store';return {**service.present(db,user,row),'unchanged':unchanged}
@router.put('/{identity}')
def revise(identity:Identity,body:service.ReviseInput,response:Response,user=Depends(reader),db=Depends(db_session)):return write(db,user,identity,'revise',body,response)
@router.post('/{identity}/sent')
def sent(identity:Identity,body:service.FactInput,response:Response,user=Depends(reader),db=Depends(db_session)):return write(db,user,identity,'sent',body,response)
@router.post('/{identity}/accepted')
def accepted(identity:Identity,body:service.FactInput,response:Response,user=Depends(reader),db=Depends(db_session)):return write(db,user,identity,'accepted',body,response)
@router.post('/{identity}/cancel')
def cancel(identity:Identity,body:service.CancelInput,response:Response,user=Depends(reader),db=Depends(db_session)):return write(db,user,identity,'cancel',body,response)
