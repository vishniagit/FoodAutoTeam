from typing import Literal
from datetime import date
import json
from fastapi import APIRouter,Depends,HTTPException,Query,Response
from pydantic import BaseModel,ConfigDict,Field,model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..quality_expiry_models import QualityExpiryPolicy,QualityExpiryMilestone
from ..security import db_session,require
from ..services.operations import claim
from ..services.audit import log
from ..services.quality_expiry import policy,preview,scan_quality_expiry,review_source_change,THRESHOLDS,ROUTE_ROLES

router=APIRouter(prefix='/quality-expiry',tags=['quality-expiry'])


class BoundedInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    @model_validator(mode='before')
    @classmethod
    def bounded(cls,value):
        try:
            if len(json.dumps(value,ensure_ascii=False,allow_nan=False))>10000:raise ValueError('Слишком большой запрос настройки сроков')
        except (ValueError,TypeError) as error:raise HTTPException(422,str(error))
        return value


class PolicyInput(BoundedInput):
    version:int=Field(ge=0,strict=True)
    enabled:bool=Field(strict=True)
    routes:dict[Literal['60','30','7','0'],Literal['product_manager','logistician','head','admin']]
    @model_validator(mode='after')
    def complete(self):
        if set(self.routes)!={str(day) for day in THRESHOLDS}:raise ValueError('Задайте роли для порогов 60, 30, 7 и 0 дней')
        return self


class RunInput(BoundedInput):
    policy_version:int=Field(ge=0,strict=True)


class SourceReviewInput(RunInput):
    expected_source_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    expected_valid_until:date
    expected_threshold:int=Field(strict=True)
    idempotency_key:str=Field(min_length=8,max_length=120)
    reason:str=Field(min_length=10,max_length=500)
    @model_validator(mode='after')
    def valid(self):
        if self.expected_threshold not in THRESHOLDS or len(self.reason.strip())<10:raise ValueError('Укажите текущий порог и основание проверки')
        return self


@router.get('/policy')
def read_policy(response:Response,user=Depends(require('compliance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return policy(db,user['tenant_id'])|{'allowed_roles':sorted(ROUTE_ROLES)}


@router.put('/policy')
def save_policy(body:PolicyInput,user=Depends(require('automation.write')),db=Depends(db_session)):
    row=db.scalar(select(QualityExpiryPolicy).where(QualityExpiryPolicy.tenant_id==user['tenant_id']).with_for_update())
    if row is None:
        if body.version!=0:raise HTTPException(409,'Настройка сроков изменилась')
        row=QualityExpiryPolicy(tenant_id=user['tenant_id'],enabled=body.enabled,routes=body.routes);db.add(row)
    else:
        claim(db,row,body.version);row.enabled=body.enabled;row.routes=body.routes
    log(db,user,'quality_expiry.policy_configured',{'enabled':body.enabled,'routes':body.routes,'previous_version':body.version})
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Настройка уже создана')
    return policy(db,user['tenant_id'])|{'allowed_roles':sorted(ROUTE_ROLES)}


@router.get('/preview')
def read_preview(response:Response,limit:int=Query(default=200,ge=1,le=500),user=Depends(require('compliance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return preview(db,user['tenant_id'],limit)


@router.get('/milestones')
def milestones(response:Response,limit:int=Query(default=100,ge=1,le=500),user=Depends(require('compliance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return [{key:getattr(row,key) for key in ('id','document_id','valid_until','threshold','route_role','policy_version','source_hash','evidence','mode','task_id','event_id','created_at')}
        for row in db.scalars(select(QualityExpiryMilestone).where(QualityExpiryMilestone.tenant_id==user['tenant_id'])
            .order_by(QualityExpiryMilestone.created_at.desc(),QualityExpiryMilestone.id).limit(limit))]


@router.post('/scan')
def run_scan(body:RunInput,user=Depends(require('automation.write')),db=Depends(db_session)):
    try:
        result=scan_quality_expiry(db,user['tenant_id'],expected_policy_version=body.policy_version)
        log(db,user,'quality_expiry.scanned',result);db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Сканирование уже выполнено параллельно; обновите данные')
    return result


@router.post('/documents/{document_id}/review-source-change')
def source_review(document_id:str,body:SourceReviewInput,user=Depends(require('automation.write')),db=Depends(db_session)):
    result=review_source_change(db,user,document_id,body);db.commit();return result
