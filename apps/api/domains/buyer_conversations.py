"""Unmounted local questions/dialogues preparation routes."""
from typing import Annotated,Literal
from fastapi import APIRouter,Depends,HTTPException,Path,Query,Response
from sqlalchemy import select,func,case,and_,or_
from sqlalchemy.exc import IntegrityError
from ..buyer_conversation_models import BuyerThread as Thread,BuyerMessage as Message,BuyerThreadEvent as Event
from ..models import now
from ..security import db_session,require,permissions
from ..services import buyer_conversations as service
from ..services.pagination import Cursor,CursorError,decode,encode,fingerprint,utc

router=APIRouter(prefix='/buyer-conversations',tags=['buyer-conversations-preparation'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]


def page(db,user,model,fields,predicates,basis,limit,cursor):
    token_hash=fingerprint('buyer-conversations:'+basis,user['tenant_id'],user['id'],user['roles'],sorted(permissions(user)),{'basis':basis})
    try:bookmark=decode(cursor,token_hash) if cursor else None
    except CursorError as error:raise HTTPException(422,str(error)) from None
    at=bookmark.as_of if bookmark else utc(now())
    query=select(*(getattr(model,key) for key in fields)).where(model.tenant_id==user['tenant_id'],model.created_at<=at,*predicates)
    if bookmark:query=query.where(or_(model.created_at<bookmark.created_at,and_(model.created_at==bookmark.created_at,model.id<bookmark.identity)))
    rows=db.execute(query.order_by(model.created_at.desc(),model.id.desc()).limit(limit+1)).mappings().all();more=len(rows)>limit;rows=rows[:limit]
    next_cursor=encode(Cursor(utc(rows[-1]['created_at']),rows[-1]['id'],at,token_hash)) if more else None
    return {'items':[dict(row) for row in rows],'has_more':more,'next_cursor':next_cursor,'limit':limit,'as_of':at,'cursor_signed':False}


def filters(channel,kind,status,sku_id,q,safety):
    predicates=[]
    for key,value in (('channel',channel),('kind',kind),('status',status),('sku_id',sku_id),('safety_flag',safety)):
        if value is not None:predicates.append(getattr(Thread,key)==value)
    if q:
        literal=q.strip().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
        predicates.append(Thread.source_id.contains(literal,escape='\\'))
    return predicates


def commit(db,callback):
    try:
        result=callback();db.commit();return result
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Источник, ключ или версия уже зарегистрированы') from None
    except Exception:
        db.rollback();raise


@router.get('/options')
def options(response:Response,user=Depends(require('reviews.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    captured=service.calendar(db,user['tenant_id'])
    return {'channels':['WB','Ozon'],'kinds':['question','dialogue'],'may_write':'reviews.write' in permissions(user),'calendar':captured,'externally_sent':False,'company_sla_default':None,'privacy_limitation':'Локальное обнаружение email/телефона; произвольные персональные данные не распознаются гарантированно'}


@router.post('',status_code=201)
def create(body:service.Create,response:Response,user=Depends(require('reviews.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return commit(db,lambda:service.create(db,user,body))


@router.get('/page')
def threads(response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),channel:Literal['WB','Ozon']|None=None,kind:Literal['question','dialogue']|None=None,status:Literal['new','draft','internally_recorded','escalated','closed']|None=None,sku_id:str|None=Query(None,max_length=100),q:str|None=Query(None,max_length=120),safety:bool|None=None,user=Depends(require('reviews.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    basis=service.canonical({'channel':channel,'kind':kind,'status':status,'sku_id':sku_id,'q':q,'safety':safety})
    return page(db,user,Thread,('id','sku_id','channel','kind','source_id','status','version','safety_flag','received_at','due_at','first_reply_at','created_at'),filters(channel,kind,status,sku_id,q,safety),basis,limit,cursor)


@router.get('/summary')
def summary(response:Response,channel:Literal['WB','Ozon']|None=None,kind:Literal['question','dialogue']|None=None,status:Literal['new','draft','internally_recorded','escalated','closed']|None=None,sku_id:str|None=Query(None,max_length=100),q:str|None=Query(None,max_length=120),safety:bool|None=None,user=Depends(require('reviews.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';instant=now()
    conditions={'sla_unknown':Thread.due_at.is_(None),'open_due_overdue':and_(Thread.status!='closed',Thread.first_reply_at.is_(None),Thread.due_at<instant),'unanswered_closed':and_(Thread.status=='closed',Thread.first_reply_at.is_(None)),'first_internal_reply_recorded':Thread.first_reply_at.is_not(None)}
    values=db.execute(select(func.count().label('total'),*(func.coalesce(func.sum(case((condition,1),else_=0)),0).label(key) for key,condition in conditions.items())).where(Thread.tenant_id==user['tenant_id'],*filters(channel,kind,status,sku_id,q,safety))).mappings().one()
    return {**dict(values),'as_of':instant,'basis':'current_locally_registered_threads','external_realtime':False,'externally_sent':False,'response_metric':'first_internal_recorded_reply_not_delivered_response'}


@router.get('/{identity}')
def detail(identity:Identity,response:Response,user=Depends(require('reviews.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';row=service.owned(db,user,identity)
    current=service.event_exact(db,user,db.scalar(select(Event.id).where(Event.tenant_id==user['tenant_id'],Event.thread_id==identity,Event.version==row.version)))
    overdue=None if row.due_at is None else row.first_reply_at is None and service.utc(row.due_at)<now()
    return {**{key:getattr(row,key) for key in ('id','sku_id','channel','kind','source_id','source_ref','version','status','safety_flag','draft','received_at','sla','due_at','first_reply_at','created_at','updated_at')},'overdue':overdue,'sla_missing_reason':'company_sla_not_declared' if row.due_at is None else None,'evidence_id':current.id,'may_write':'reviews.write' in permissions(user),'externally_sent':False,'company_sla_verified':False}


@router.post('/{identity}/actions')
def action(identity:Identity,body:service.Action,response:Response,user=Depends(require('reviews.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return commit(db,lambda:service.act(db,user,identity,body))


@router.get('/{identity}/messages-page')
def messages(identity:Identity,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('reviews.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';service.owned(db,user,identity)
    return page(db,user,Message,('id','thread_id','direction','source_id','occurred_at','created_at'),[Message.thread_id==identity],'messages:'+identity,limit,cursor)


@router.get('/{identity}/messages/{message_id}')
def message(identity:Identity,message_id:Identity,response:Response,user=Depends(require('reviews.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';service.owned(db,user,identity)
    row=db.execute(select(Message.id,Message.thread_id,Message.direction,Message.source_id,Message.source_ref,Message.occurred_at,Message.created_at,case((func.length(Message.text)<=4000,Message.text),else_=None).label('text')).where(Message.tenant_id==user['tenant_id'],Message.thread_id==identity,Message.id==message_id)).mappings().first()
    if row is None:raise HTTPException(404,'Сообщение не найдено')
    return {**dict(row),'immutable':True,'source_state':'available' if row['text'] is not None else 'invalid_or_capped','externally_sent':False}


@router.get('/{identity}/history-page')
def history(identity:Identity,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('reviews.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';service.owned(db,user,identity)
    return page(db,user,Event,('id','thread_id','version','action','created_at'),[Event.thread_id==identity],'history:'+identity,limit,cursor)


@router.get('/{identity}/history/{event_id}')
def evidence(identity:Identity,event_id:Identity,response:Response,user=Depends(require('reviews.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';service.owned(db,user,identity);row=service.event_exact(db,user,event_id)
    if row.thread_id!=identity:raise HTTPException(404,'Основание не найдено')
    return {'id':row.id,'thread_id':row.thread_id,'version':row.version,'action':row.action,'created_at':row.created_at,'snapshot':row.snapshot,'immutable':True,'integrity':'selected_snapshot_and_predecessor_verified','externally_sent':False}
