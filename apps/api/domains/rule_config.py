"""Explicit versioned internal rule configuration."""
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Path,Query,Response
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictInt,field_validator
from sqlalchemy import select
from sqlalchemy.orm import load_only
from ..rule_config_models import RuleConfigEvidence as Evidence
from ..security import db_session,require
from ..services import rule_config as service

router=APIRouter(prefix='/automation-config',tags=['automation-config'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]


class Configure(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:StrictInt=Field(ge=1,le=1000000000)
    enabled:StrictBool
    threshold:StrictInt=Field(ge=1,le=1000000)
    schedule_minutes:StrictInt=Field(ge=0,le=10080)
    source_note:str=Field(min_length=3,max_length=2000)
    idempotency_key:UUID

    @field_validator('source_note')
    @classmethod
    def meaningful(cls,value):
        if len(value.strip())<3 or any(ord(c)<32 and c not in '\n\r\t' for c in value):raise ValueError('Укажите понятное основание настройки')
        return value


@router.get('/rules/{identity}')
def read(identity:Identity,response:Response,user=Depends(require('automation.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.describe(db,user,identity)


@router.put('/rules/{identity}')
def configure(identity:Identity,body:Configure,response:Response,user=Depends(require('automation.write')),db=Depends(db_session)):
    row,unchanged=service.save(db,user,identity,body.model_dump(mode='json'));db.commit()
    current=service.describe(db,user,identity)
    response.headers['Cache-Control']='no-store'
    return {**current,'evidence':service.metadata(row,current['configuration']['config_version']),'unchanged':unchanged}


@router.get('/rules/{identity}/history-page')
def history(identity:Identity,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('automation.write')),db=Depends(db_session)):
    config,_=service.current(db,user,identity)
    fields=('id','rule_id','config_version','action','observed_at','configured_at','source_note','snapshot_hash','payload_hash')
    query=select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.rule_id==identity).options(load_only(*(getattr(Evidence,key) for key in fields)))
    # Generic helper expects created_at; use observed_at explicitly as its clock.
    from ..services.pagination import Cursor,CursorError,decode,encode,fingerprint,utc
    from ..security import permissions
    from ..models import now
    from sqlalchemy import and_,or_
    digest=fingerprint('rule-config-history',user['tenant_id'],user['id'],user['roles'],sorted(permissions(user)),{'rule_id':identity})
    try:bookmark=decode(cursor,digest) if cursor else None
    except CursorError as error:raise HTTPException(422,str(error)) from None
    at=bookmark.as_of if bookmark else utc(now());query=query.where(Evidence.observed_at<=at)
    if bookmark:query=query.where(or_(Evidence.observed_at<bookmark.created_at,and_(Evidence.observed_at==bookmark.created_at,Evidence.id<bookmark.identity)))
    rows=db.scalars(query.order_by(Evidence.observed_at.desc(),Evidence.id.desc()).limit(limit+1)).all();more=len(rows)>limit;rows=rows[:limit]
    token=encode(Cursor(utc(rows[-1].observed_at),rows[-1].id,at,digest)) if more else None
    response.headers['Cache-Control']='no-store'
    return {'items':[service.metadata(row,config['config_version']) for row in rows],'has_more':more,'next_cursor':token,'limit':limit,'as_of':at.isoformat(),'cursor_signed':False}


@router.get('/rules/{identity}/evidence/{evidence_id}')
def exact(identity:Identity,evidence_id:Identity,response:Response,user=Depends(require('automation.write')),db=Depends(db_session)):
    config,_=service.current(db,user,identity)
    row=service.evidence(db,user['tenant_id'],identity,evidence_id)
    if row is None:raise HTTPException(404,'Снимок настройки не найден')
    value=service.metadata(row,config['config_version']);valid=service.valid(row)
    response.headers['Cache-Control']='no-store'
    return {**value,'integrity':'verified' if valid else 'invalid','snapshot':row.snapshot if valid else None}
