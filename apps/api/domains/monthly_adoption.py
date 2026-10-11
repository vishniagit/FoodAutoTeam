"""Prepared manual monthly adoption routes; registration is a later release step."""
from datetime import date, datetime
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator
from sqlalchemy import select
from sqlalchemy.orm import load_only
from ..monthly_adoption_models import MonthlyAdoptionReport, MonthlySurveyEvidence
from ..security import db_session, require
from ..services import monthly_adoption_runtime as service
from .paged_lists import page

router=APIRouter(prefix='/monthly-adoption',tags=['monthly-adoption'])


class SurveyInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    business_month:date
    role:str=Field(min_length=1,max_length=50)
    expected_revision:StrictInt=Field(ge=0)
    previous_hash:str|None=Field(None,pattern=r'^[a-f0-9]{64}$')
    idempotency_key:str=Field(min_length=8,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+$')
    reported_at:datetime|None=None
    used_platform:StrictBool|None=None
    usefulness:StrictInt|None=Field(None,ge=1,le=5)
    subjective_saved_hours:Decimal|None=Field(None,ge=0,le=744,max_digits=5,decimal_places=2)
    source_ref:str=Field(min_length=3,max_length=500)
    note:str=Field('',max_length=4000)
    correction_reason:str=Field('',max_length=1000)

    @field_validator('subjective_saved_hours',mode='before')
    @classmethod
    def exact_decimal(cls,value):
        if value is not None and not isinstance(value,(str,Decimal)):raise ValueError('Use an exact Decimal string')
        return value


class NormativeCount(BaseModel):
    model_config=ConfigDict(extra='forbid')
    role:str=Field(min_length=1,max_length=50)
    type_code:str=Field(min_length=1,max_length=80,pattern=r'^[A-Za-z0-9_.:-]+$')
    operation_count:StrictInt=Field(ge=0,le=10000000)
    source_ref:str=Field(min_length=3,max_length=500)


class ReportInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    business_month:date
    expected_roles:list[str]=Field(default_factory=list,max_length=10)
    role_scope_source:str|None=Field(None,min_length=3,max_length=500)
    normative_counts:list[NormativeCount]=Field(default_factory=list,max_length=1000)


class RecordInput(ReportInput):
    expected_source_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    idempotency_key:str=Field(min_length=8,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+$')


@router.post('/surveys',status_code=201)
def survey(body:SurveyInput,request:Request,response:Response,user=Depends(require('tasks.write')),auth_db=Depends(db_session)):
    service.finish_auth_reads(auth_db);response.headers['Cache-Control']='no-store'
    return service.submit(request.app.state.engine,user,body)


@router.get('/surveys')
def survey_history(request:Request,response:Response,business_month:date,role:str=Query(min_length=1,max_length=50),
    limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('tasks.read')),auth_db=Depends(db_session)):
    service.own_role(user,role);service.finish_auth_reads(auth_db)
    with service.transaction(request.app.state.engine) as db:
        query=select(MonthlySurveyEvidence).options(load_only(MonthlySurveyEvidence.id,MonthlySurveyEvidence.tenant_id,MonthlySurveyEvidence.role,
            MonthlySurveyEvidence.business_month,MonthlySurveyEvidence.revision,MonthlySurveyEvidence.evidence_hash,MonthlySurveyEvidence.timezone,
            MonthlySurveyEvidence.calendar_version,MonthlySurveyEvidence.created_at,raiseload=True))
        return page(db,user,'monthly-surveys',query.where(MonthlySurveyEvidence.tenant_id==user['tenant_id'],
            MonthlySurveyEvidence.actor==user['id'],MonthlySurveyEvidence.role==role,MonthlySurveyEvidence.business_month==business_month),
            MonthlySurveyEvidence,{'month':business_month.isoformat(),'role':role},limit,cursor,lambda rows:[{'id':row.id,'revision':row.revision,
                'evidence_hash':row.evidence_hash,'role':row.role,'business_month':row.business_month.isoformat(),'timezone':row.timezone,
                'created_at':row.created_at.isoformat()} for row in rows],response)


@router.get('/survey-current')
def current(request:Request,response:Response,business_month:date,role:str=Query(min_length=1,max_length=50),
    user=Depends(require('tasks.read')),auth_db=Depends(db_session)):
    service.own_role(user,role);service.finish_auth_reads(auth_db);response.headers['Cache-Control']='no-store'
    with service.transaction(request.app.state.engine) as db:
        row=db.scalar(select(MonthlySurveyEvidence).where(MonthlySurveyEvidence.tenant_id==user['tenant_id'],MonthlySurveyEvidence.actor==user['id'],
            MonthlySurveyEvidence.role==role,MonthlySurveyEvidence.business_month==business_month).order_by(MonthlySurveyEvidence.revision.desc()).limit(1))
        return {'current':service.survey_present(row) if row else None,'business_month':business_month.isoformat(),'role':role}


@router.post('/report-preview')
def preview(body:ReportInput,request:Request,response:Response,user=Depends(require('tasks.read')),auth_db=Depends(db_session)):
    service.manager(user);service.finish_auth_reads(auth_db);response.headers['Cache-Control']='no-store'
    return service.preview(request.app.state.engine,user,body)


@router.post('/reports',status_code=201)
def record(body:RecordInput,request:Request,response:Response,user=Depends(require('automation.write')),auth_db=Depends(db_session)):
    service.manager(user);service.finish_auth_reads(auth_db);response.headers['Cache-Control']='no-store'
    return service.record(request.app.state.engine,user,body)


@router.get('/reports')
def history(request:Request,response:Response,business_month:date|None=None,limit:int=Query(25,ge=1,le=100),
    cursor:str|None=Query(None,max_length=2048),user=Depends(require('tasks.read')),auth_db=Depends(db_session)):
    service.manager(user);service.finish_auth_reads(auth_db)
    with service.transaction(request.app.state.engine) as db:
        query=select(MonthlyAdoptionReport).options(load_only(MonthlyAdoptionReport.id,MonthlyAdoptionReport.tenant_id,
            MonthlyAdoptionReport.business_month,MonthlyAdoptionReport.timezone,MonthlyAdoptionReport.created_at,raiseload=True))
        query=query.where(MonthlyAdoptionReport.tenant_id==user['tenant_id'])
        if business_month is not None:query=query.where(MonthlyAdoptionReport.business_month==business_month)
        return page(db,user,'monthly-reports',query,MonthlyAdoptionReport,{'month':business_month.isoformat() if business_month else None},
            limit,cursor,lambda rows:[{'id':row.id,'business_month':row.business_month.isoformat(),'timezone':row.timezone,'captured_at':row.created_at.isoformat()} for row in rows],response)


@router.get('/reports/{identity}')
def detail(identity:str,request:Request,response:Response,user=Depends(require('tasks.read')),auth_db=Depends(db_session)):
    service.manager(user);service.finish_auth_reads(auth_db);response.headers['Cache-Control']='no-store'
    with service.transaction(request.app.state.engine) as db:
        row=db.scalar(select(MonthlyAdoptionReport).where(MonthlyAdoptionReport.tenant_id==user['tenant_id'],MonthlyAdoptionReport.id==identity))
        if row is None:raise HTTPException(404,'Отчёт не найден')
        return service.report_present(row)


@router.get('/surveys/{identity}')
def survey_detail(identity:str=Path(min_length=1,max_length=100),request:Request=None,response:Response=None,
    user=Depends(require('tasks.read')),auth_db=Depends(db_session)):
    service.finish_auth_reads(auth_db);response.headers['Cache-Control']='no-store'
    with service.transaction(request.app.state.engine) as db:
        row=db.scalar(select(MonthlySurveyEvidence).where(MonthlySurveyEvidence.tenant_id==user['tenant_id'],MonthlySurveyEvidence.actor==user['id'],MonthlySurveyEvidence.id==identity))
        if row is None:raise HTTPException(404,'Анкета не найдена')
        service.own_role(user,row.role)
        return service.survey_present(row)
