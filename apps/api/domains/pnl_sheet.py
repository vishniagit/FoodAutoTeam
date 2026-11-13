"""Versioned multi-month spreadsheet; no second accounting ledger."""
from typing import Literal,Any
from uuid import UUID
from fastapi import APIRouter,Depends,Response,HTTPException,Query
from pydantic import BaseModel,ConfigDict,Field,field_validator
from sqlalchemy.exc import IntegrityError,DBAPIError
from ..security import require,db_session
from ..services import pnl_sheet as service

router=APIRouter(prefix='/pnl-sheet',tags=['pnl-sheet'])


class Save(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_key:UUID
    mode:Literal['actual','budget','forecast']='actual'
    reason:str=Field(min_length=3,max_length=1000)
    months:list[dict[str,Any]]=Field(min_length=1,max_length=12)

    @field_validator('reason')
    @classmethod
    def trim(cls,value):
        value=value.strip()
        if len(value)<3:raise ValueError('Укажите причину изменений')
        return value


def no_cache(response):response.headers['Cache-Control']='no-store'


@router.get('')
def report(response:Response,since:str=Query(pattern=r'^\d{4}-\d{2}$'),until:str=Query(pattern=r'^\d{4}-\d{2}$'),
           user=Depends(require('finance.read')),db=Depends(db_session)):
    no_cache(response)
    with service.transaction(db) as reader:return service.report(reader,user,since,until)


@router.post('/save')
def save(body:Save,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    no_cache(response)
    # A snapshot opened while waiting for the tenant lock can require a fresh
    # transaction. Retrying preserves the same durable idempotency key.
    for attempt in range(3):
        try:
            with service.transaction(db,write=True,tenant=user['tenant_id']) as writer:return service.save(writer,user,body)
        except DBAPIError as error:
            db.rollback();state=getattr(error.orig,'sqlstate',None)
            if attempt<2 and state in {'40001','40P01','23505'}:continue
            if isinstance(error,IntegrityError) or state in {'40001','40P01'}:
                raise HTTPException(409,'Другой пользователь изменил таблицу; сохраните свой черновик и обновите данные') from None
            raise


@router.get('/history')
def history(response:Response,since:str=Query(pattern=r'^\d{4}-\d{2}$'),until:str=Query(pattern=r'^\d{4}-\d{2}$'),
            offset:int=Query(default=0,ge=0),user=Depends(require('finance.read')),db=Depends(db_session)):
    no_cache(response)
    with service.transaction(db) as reader:return service.history(reader,user,since,until,offset)
