"""Explicit XLSX defect registration and operator decisions; no automatic import."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..defect_models import DataDefect
from ..security import db_session, require, ROLES
from ..services import import_defects as service
from .sku_matrix import Preview
from .paged_lists import page

router=APIRouter(prefix='/import-defects',tags=['import-defects'])


class RecordPreview(Preview):
    source_sha256: str=Field(pattern=r'^[a-f0-9]{64}$')
    catalog_hash: str=Field(pattern=r'^[a-f0-9]{64}$')
    owner_role: str=Field(default='product_manager',max_length=40)
    assignee_id: str | None=Field(default=None,min_length=1,max_length=100)


class Decision(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version: StrictInt=Field(ge=1)
    status: Literal['resolved','dismissed']
    reason: str=Field(min_length=3,max_length=1000)

    @field_validator('reason')
    @classmethod
    def meaningful(cls,value):
        value=value.strip()
        if len(value)<3:raise ValueError('Укажите содержательное основание')
        return value


def list_defects(response:Response,limit:int=Query(25,ge=1,le=100),cursor:str | None=Query(None,max_length=2048),
    status:Literal['open','resolved','dismissed'] | None=None,kind:str | None=Query(None,max_length=40),
    owner_role:str | None=Query(None,max_length=40),user=Depends(require('quality.read')),db=Depends(db_session)):
    if kind is not None and kind not in service.KINDS:raise HTTPException(422,'Неизвестный тип дефекта')
    if owner_role is not None and owner_role not in ROLES:raise HTTPException(422,'Неизвестная роль')
    query=select(DataDefect).where(DataDefect.tenant_id==user['tenant_id'])
    for column,value in ((DataDefect.status,status),(DataDefect.kind,kind),(DataDefect.owner_role,owner_role)):
        if value is not None:query=query.where(column==value)
    return page(db,user,'import-defects',query,DataDefect,{'status':status,'kind':kind,'owner_role':owner_role},
        limit,cursor,lambda records:service.present_many(db,user,records),response)


def record(body:RecordPreview,response:Response,user=Depends(require('catalog.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    try:
        result=service.record_preview(db,user,body)
        db.commit();return result
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Регистрация выполняется параллельно; повторите запрос') from None


def decide(identity:str,body:Decision,response:Response,user=Depends(require('catalog.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    row=service.decide(db,user,identity,body);db.commit();db.refresh(row)
    return service.present_many(db,user,[row])[0]
