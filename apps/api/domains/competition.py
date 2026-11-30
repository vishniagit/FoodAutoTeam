"""Tenant-scoped read-only marketplace guidance and selected competitor history."""
from datetime import datetime
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..security import db_session, require
from ..competition_models import CompetitionObservation as Observation
from ..services import competition as service
from ..services.operations import claim
from ..services.audit import log

router=APIRouter(prefix='/competition',tags=['competition'])


class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')
    @field_validator('*',mode='before')
    @classmethod
    def decimal_input(cls,value,info):
        if info.field_name in ('price','own_price','delivery','own_quantity','rival_quantity') and isinstance(value,(float,bool)):
            raise ValueError('Передавайте точное десятичное значение строкой')
        return value.strip() if isinstance(value,str) else value


class NewWatch(Input):
    offer_id:str=Field(min_length=1,max_length=120)
    provider:Literal['wb','ozon','ym']
    seller:str=Field(min_length=1,max_length=200)
    url:str=Field(min_length=10,max_length=1500)
    region:str=Field(min_length=1,max_length=120)
    unit:Literal['kg','l','piece']
    own_quantity:Decimal=Field(gt=0,max_digits=14,decimal_places=4)
    rival_quantity:Decimal=Field(gt=0,max_digits=14,decimal_places=4)


class NewObservation(Input):
    request_key:str=Field(min_length=8,max_length=120)
    observed_at:datetime
    price:Decimal=Field(gt=0,max_digits=18,decimal_places=2)
    own_price:Decimal|None=Field(default=None,gt=0,max_digits=18,decimal_places=2)
    delivery:Decimal|None=Field(default=None,ge=0,max_digits=18,decimal_places=2)
    available:StrictBool|None=None
    condition:Literal['regular','loyalty']='regular'
    note:str=Field(default='',max_length=1000)
    @field_validator('observed_at')
    @classmethod
    def aware(cls,value):
        if value.tzinfo is None: raise ValueError('Нужен часовой пояс наблюдения')
        return value


class Enabled(Input):
    version:StrictInt=Field(ge=1)
    enabled:StrictBool


def commit(db):
    try: db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Данные уже сохранены другим запросом; обновите страницу') from None


@router.get('')
def overview(response:Response,user=Depends(require('sales.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.overview(db,user)


@router.post('/watches',status_code=201)
def add(body:NewWatch,user=Depends(require('sales.write')),db=Depends(db_session)):
    row=service.add_watch(db,user,body);commit(db)
    return service.watch_data(row)


@router.patch('/watches/{identity}')
def enabled(identity:str,body:Enabled,user=Depends(require('sales.write')),db=Depends(db_session)):
    row=service.watch(db,user['tenant_id'],identity);claim(db,row,body.version);row.enabled=body.enabled
    log(db,user,'competition.watch_configured',{'watch_id':row.id,'enabled':row.enabled});commit(db)
    return service.watch_data(row)


@router.post('/watches/{identity}/observations',status_code=201)
def observe(identity:str,body:NewObservation,user=Depends(require('sales.write')),db=Depends(db_session)):
    if body.request_key.startswith('import:'):raise HTTPException(422,'Этот ключ зарезервирован для загрузки файлов')
    row=service.observe(db,user,service.watch(db,user['tenant_id'],identity,lock=True),body);commit(db)
    return service.observation_data(row)


@router.get('/watches/{identity}/history')
def history(identity:str,response:Response,limit:int=Query(50,ge=1,le=200),user=Depends(require('sales.read')),db=Depends(db_session)):
    service.watch(db,user['tenant_id'],identity);response.headers['Cache-Control']='no-store'
    rows=db.scalars(select(Observation).where(Observation.tenant_id==user['tenant_id'],Observation.watch_id==identity).order_by(Observation.observed_at.desc(),Observation.created_at.desc(),Observation.id.desc()).limit(limit))
    return {'items':[service.observation_data(row) for row in rows]}
