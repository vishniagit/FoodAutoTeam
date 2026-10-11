"""Unregistered next-release schedule controls; explicit separate auto opt-in."""
from fastapi import APIRouter,Depends,Path,Query,Request,Response
from sqlalchemy import select
from sqlalchemy.orm import load_only
from typing import Literal
from ..forecast_quality_job_models import ForecastQualityJobDelivery
from ..security import require,db_session
from ..services import forecast_quality_runtime as runtime,forecast_quality_worker as worker
from ..services.scoped_forecast import Scope
from .forecast_quality import DemandScope,query_scope,finish
from .paged_lists import page

router=APIRouter(prefix='/forecast-quality',tags=['forecast-quality-automation'])

class AutomationInput(worker.JobConfig):
    scope:DemandScope

@router.get('/{sku_id}/automation')
def current(request:Request,response:Response,sku_id:str=Path(min_length=1,max_length=100),channel:Literal['WB','Ozon']|None=None,
    manual_account_label:str|None=Query(None,min_length=1,max_length=100),user=Depends(require('procurement.read')),auth_db=Depends(db_session)):
    scope=query_scope(channel,manual_account_label);finish(response,auth_db)
    return worker.get_config(request.app.state.engine,user,sku_id,Scope(**scope.model_dump()))

@router.put('/{sku_id}/automation')
def configure(body:AutomationInput,request:Request,response:Response,sku_id:str=Path(min_length=1,max_length=100),
    user=Depends(require('automation.write')),auth_db=Depends(db_session)):
    finish(response,auth_db)
    return worker.configure(request.app.state.engine,user,sku_id,Scope(**body.scope.model_dump()),body)

@router.get('/{sku_id}/automation/history')
def history(request:Request,response:Response,sku_id:str=Path(min_length=1,max_length=100),channel:Literal['WB','Ozon']|None=None,
    manual_account_label:str|None=Query(None,min_length=1,max_length=100),limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
    user=Depends(require('procurement.read')),auth_db=Depends(db_session)):
    scope=query_scope(channel,manual_account_label);finish(response,auth_db)
    with runtime.transaction(request.app.state.engine) as db:
        runtime.owned_sku(db,user,sku_id);fingerprint=runtime.scope_hash(Scope(**scope.model_dump()))
        fields=('id','tenant_id','sku_id','week_start','job_version','policy_version','evidence_id','created_at','source_hash')
        query=select(ForecastQualityJobDelivery).options(load_only(*(getattr(ForecastQualityJobDelivery,k) for k in fields),raiseload=True)).where(
            ForecastQualityJobDelivery.tenant_id==user['tenant_id'],ForecastQualityJobDelivery.sku_id==sku_id,ForecastQualityJobDelivery.scope_hash==fingerprint)
        return page(db,user,'weekly-quality-automation-history',query,ForecastQualityJobDelivery,{'sku':sku_id,'scope':scope.model_dump()},limit,cursor,
            lambda rows:[{k:getattr(row,k).isoformat() if k in ('week_start','created_at') else getattr(row,k) for k in fields if k!='tenant_id'} for row in rows],response)

@router.get('/automation-deliveries/{identity}')
def detail(request:Request,response:Response,identity:str=Path(min_length=1,max_length=100),user=Depends(require('procurement.read')),auth_db=Depends(db_session)):
    from fastapi import HTTPException
    finish(response,auth_db)
    with runtime.transaction(request.app.state.engine) as db:
        row=db.scalar(select(ForecastQualityJobDelivery).where(ForecastQualityJobDelivery.id==identity,ForecastQualityJobDelivery.tenant_id==user['tenant_id']))
        if row is None:raise HTTPException(404,'Доставка недельного среза не найдена')
        evidence=runtime.owned_evidence(db,user,row.evidence_id)
        if evidence.sku_id!=row.sku_id or evidence.scope_hash!=row.scope_hash or evidence.week_start!=row.week_start or evidence.source_hash!=row.source_hash or evidence.policy_version!=row.policy_version or evidence.basis!='weekly_forecast':
            raise HTTPException(409,'Нарушена привязка доставки')
        presented=runtime.present(db,user,evidence)
        return {**{k:getattr(row,k).isoformat() if k in ('week_start','created_at') else getattr(row,k) for k in
            ('id','sku_id','week_start','job_version','policy_version','evidence_id','created_at','source_hash')},
            'report':presented['report'],'source_current':presented['source_current'],'origin':'scheduled_weekly_job','auto_schedule_used':True,'immutable':True,'external_writes':0}
