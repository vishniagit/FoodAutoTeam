"""Standalone preparation router: deliberately not mounted in main.py."""
from typing import Annotated
from fastapi import APIRouter,Depends,HTTPException,Path,Query,Response
from sqlalchemy import and_,or_,select
from sqlalchemy.exc import IntegrityError
from ..security import db_session,permissions,require
from ..models import now
from ..sku_launch_models import SKULaunchRequest as Request,SKULaunchEvidence as Evidence
from ..services import sku_launch as service
from ..services.pagination import Cursor,CursorError,decode,encode,fingerprint,utc

router=APIRouter(prefix='/sku-launch',tags=['sku-launch'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]


def page(db,user,model,filters,limit,cursor):
    binding=fingerprint('sku-launch-'+model.__tablename__,user['tenant_id'],user['id'],user['roles'],sorted(permissions(user)),filters)
    try:bookmark=decode(cursor,binding) if cursor else None
    except CursorError as error:raise HTTPException(422,str(error)) from None
    at=bookmark.as_of if bookmark else utc(now())
    names=('id','idea_id','idea_version','internal_code','status','version','sku_id','created_at') if model is Request else ('id','request_id','version','action','created_at')
    query=select(*(getattr(model,key) for key in names)).where(model.tenant_id==user['tenant_id'],model.created_at<=at)
    for key,value in filters.items():query=query.where(getattr(model,key)==value)
    if bookmark:query=query.where(or_(model.created_at<bookmark.created_at,and_(model.created_at==bookmark.created_at,model.id<bookmark.identity)))
    rows=db.execute(query.order_by(model.created_at.desc(),model.id.desc()).limit(limit+1)).mappings().all()
    more=len(rows)>limit;rows=rows[:limit]
    token=encode(Cursor(utc(rows[-1]['created_at']),rows[-1]['id'],at,binding)) if more else None
    return {'items':[{**dict(row),'created_at':utc(row['created_at']).isoformat()} for row in rows],
        'next_cursor':token,'has_more':more,'limit':limit,'as_of':at.isoformat(),'cursor_signed':False,
        'source_currency_checked':False,'company_accepted':False}


def commit(db):
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Конфликт кода, EAN или ключа действия') from None


@router.post('/requests',status_code=201)
def create(body:service.Create,response:Response,user=Depends(require('catalog.write')),db=Depends(db_session)):
    try:value=service.create(db,user,body);commit(db)
    except Exception:db.rollback();raise
    response.headers['Cache-Control']='no-store';return value


@router.get('/requests-page')
def requests(response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('catalog.read')),db=Depends(db_session)):
    service.authorize(user);response.headers['Cache-Control']='no-store'
    return page(db,user,Request,{},limit,cursor)


@router.get('/requests/{identity}')
def exact(identity:Identity,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    service.authorize(user);row=service.owned(db,user,identity);entry=service.latest(db,row)
    response.headers['Cache-Control']='no-store';return service.evidence_present(db,user,row,entry)


@router.post('/requests/{identity}/actions')
def action(identity:Identity,body:service.Action,response:Response,user=Depends(require('catalog.write')),db=Depends(db_session)):
    try:value=service.action(db,user,identity,body);commit(db)
    except Exception:db.rollback();raise
    response.headers['Cache-Control']='no-store';return value


@router.get('/requests/{identity}/history-page')
def history(identity:Identity,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('catalog.read')),db=Depends(db_session)):
    service.authorize(user);service.owned(db,user,identity);response.headers['Cache-Control']='no-store'
    return page(db,user,Evidence,{'request_id':identity},limit,cursor)


@router.get('/requests/{identity}/evidence/{evidence_id}')
def evidence(identity:Identity,evidence_id:Identity,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    service.authorize(user);row=service.owned(db,user,identity)
    entry=db.scalar(select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.request_id==identity,Evidence.id==evidence_id,service.byte_length(db,Evidence.snapshot)<=service.MAX_BYTES))
    if entry is None:raise HTTPException(404,'Основание не найдено')
    response.headers['Cache-Control']='no-store';return service.evidence_present(db,user,row,entry)
