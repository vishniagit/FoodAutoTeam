"""Unregistered standalone internal payment plan API; no external execution."""
from datetime import date
from fastapi import APIRouter,Depends,HTTPException,Query,Response
from sqlalchemy import select
from sqlalchemy.orm import load_only
from sqlalchemy.exc import IntegrityError
from ..security import actor,db_session
from ..order_payment_models import OrderPaymentPlan as Plan,OrderPaymentEvidence as Evidence
from ..services import order_payments as service
from .paged_lists import page
from .paged_lists import clean_search
from ..workspace_models import CashEntry
from ..services.search import contains_text

router=APIRouter(prefix='/order-payments',tags=['internal-order-payments'])

def cash_right(user):
    if 'finance.read' not in service.permissions(user):raise HTTPException(403,'Строки ДДС доступны только с finance.read')

def cash_data(row):
    return {'id':row.id,'day':str(row.day),'label':row.label,'amount':str(row.amount),'source_hash':service.digest(service.cash_snapshot(row)),'manual':True,'has_version':False}

@router.get('/cash-options')
def cash_options(response:Response,q:str|None=Query(None,min_length=1,max_length=120),limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(actor),db=Depends(db_session)):
    cash_right(user);q=clean_search(q)
    query=select(CashEntry).options(load_only(CashEntry.id,CashEntry.day,CashEntry.label,CashEntry.amount,CashEntry.actual,CashEntry.created_at,raiseload=True)).where(CashEntry.tenant_id==user['tenant_id'],CashEntry.actual.is_(False),CashEntry.amount<0)
    if q:query=query.where(contains_text(db,(CashEntry.label,),q))
    return page(db,user,'order-payment-cash-options',query,CashEntry,{'q':q},limit,cursor,lambda rows:[cash_data(row) for row in rows],response)

@router.get('/cash-options/{identity}')
def cash_option(identity:str,response:Response,user=Depends(actor),db=Depends(db_session)):
    cash_right(user);row=service.cash(db,user,identity)
    if row is None or row.actual or row.amount>=0:raise HTTPException(404,'Плановая строка выбытия не найдена')
    response.headers['Cache-Control']='no-store';return cash_data(row)

def perform(db,user,order_id,body,action):
    try:result=service.save(db,user,order_id,body,action);db.commit();return result
    except IntegrityError:db.rollback();raise HTTPException(409,'Версия плана, ключ запроса или связь ДДС уже заняты') from None
    except Exception:db.rollback();raise

@router.get('/calendar')
def calendar(response:Response,start:date,opening:str|None=Query(None,max_length=30),user=Depends(actor),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.calendar(db,user,start,opening)

@router.get('/plans')
def plans(response:Response,status:str|None=Query(None,max_length=20),limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(actor),db=Depends(db_session)):
    service.authorize(user)
    if status is not None and status not in ('draft','ready','cancelled'):raise HTTPException(422,'Неизвестный статус')
    query=select(Plan).options(load_only(Plan.id,Plan.order_id,Plan.order_version,Plan.version,Plan.status,Plan.total_units,Plan.created_at,Plan.updated_at,raiseload=True)).where(Plan.tenant_id==user['tenant_id'])
    if status:query=query.where(Plan.status==status)
    def present(rows):return [{**{k:getattr(row,k) for k in ('id','order_id','order_version','version','status')},'total':service.money(row.total_units),'created_at':service.utc(row.created_at).isoformat(),'updated_at':service.utc(row.updated_at).isoformat(),'internal_readiness_only':True} for row in rows]
    return page(db,user,'order-payment-plan',query,Plan,{'status':status},limit,cursor,present,response)

@router.get('/evidence/{identity}')
def evidence(identity:str,response:Response,user=Depends(actor),db=Depends(db_session)):
    service.authorize(user);entry=service.bounded_evidence(db,select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.id==identity))
    if entry is None:raise HTTPException(404,'Свидетельство не найдено')
    response.headers['Cache-Control']='no-store';return service.evidence_present(db,user,entry)

@router.get('/orders/{order_id}')
def context(order_id:str,response:Response,user=Depends(actor),db=Depends(db_session)):
    service.authorize(user);order,total=service.order(db,user,order_id);current=service.plan(db,user,order_id,True)
    response.headers['Cache-Control']='no-store';return {'order_id':order.id,'order_version':order.version,'status':order.status,'total':service.money(total),'currency':'RUB','configured':current is not None,'plan':service.present(db,user,current) if current else None,'may_propose':bool(service.permissions(user)&{'procurement.order.write','finance.write'}),'may_confirm':'finance.write' in service.permissions(user),'payment_authorization':False}

@router.get('/plans/{identity}')
def detail(identity:str,response:Response,user=Depends(actor),db=Depends(db_session)):
    service.authorize(user);row=service.plan(db,user,identity)
    if row is None:raise HTTPException(404,'План не найден')
    response.headers['Cache-Control']='no-store';return service.present(db,user,row)

@router.get('/plans/{identity}/history')
def history(identity:str,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(actor),db=Depends(db_session)):
    service.authorize(user)
    if service.plan(db,user,identity) is None:raise HTTPException(404,'План не найден')
    query=select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.plan_id==identity).options(load_only(Evidence.id,Evidence.plan_id,Evidence.sequence,Evidence.action,Evidence.order_version,Evidence.payment_stage_id,Evidence.payment_units,Evidence.payment_on,Evidence.created_at,raiseload=True))
    def present(rows):return [{**{k:getattr(row,k) for k in ('id','plan_id','sequence','action','order_version','payment_stage_id')},'payment_amount':service.money(row.payment_units) if row.payment_units is not None else None,'payment_on':str(row.payment_on) if row.payment_on else None,'created_at':service.utc(row.created_at).isoformat(),'immutable':True,'integrity_checked':False} for row in rows]
    return page(db,user,'order-payment-history',query,Evidence,{'plan_id':identity},limit,cursor,present,response)

@router.put('/orders/{order_id}/terms')
def terms(order_id:str,body:service.TermsInput,response:Response,user=Depends(actor),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return perform(db,user,order_id,body,'terms')

@router.post('/orders/{order_id}/confirm')
def confirm(order_id:str,body:service.ActionInput,response:Response,user=Depends(actor),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return perform(db,user,order_id,body,'confirm')

@router.post('/orders/{order_id}/cancel')
def cancel(order_id:str,body:service.ActionInput,response:Response,user=Depends(actor),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return perform(db,user,order_id,body,'cancel')

@router.post('/orders/{order_id}/payments')
def payment(order_id:str,body:service.PaymentInput,response:Response,user=Depends(actor),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return perform(db,user,order_id,body,'payment')
