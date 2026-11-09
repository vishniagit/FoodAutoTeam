"""Customer orders tied to CRM, stock documents and explicitly attributed cash."""
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import IntegrityError
from ..security import actor, db_session
from ..services import b2b_orders as service

router=APIRouter(prefix='/v2/b2b/orders',tags=['b2b-orders'])


def reader(user=Depends(actor)):
    service.require_read(user)
    return user


def commit(db, action):
    try:
        result=action();db.commit();return result
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Заказ изменяется параллельно; перечитайте его и повторите тот же запрос') from None


@router.get('')
def listing(response:Response,deal_id:str|None=Query(None,max_length=100),customer_id:str|None=Query(None,max_length=100),
            offset:int=Query(0,ge=0,le=100000),limit:int=Query(25,ge=1,le=100),user=Depends(reader),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.listing(db,user,deal_id=deal_id,customer_id=customer_id,offset=offset,limit=limit)


@router.get('/cash-options')
def cash_options(response:Response,q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=100000),user=Depends(reader),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.cash_options(db,user,q,offset)


@router.get('/deal-options')
def deal_options(response:Response,q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=100000),identity:str|None=Query(None,max_length=100),user=Depends(reader),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.deal_options(db,user,q,offset,identity)


@router.get('/issue-options')
def issue_options(response:Response,sku_id:str=Query(min_length=1,max_length=100),offset:int=Query(0,ge=0,le=100000),user=Depends(reader),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.issue_options(db,user,sku_id,offset)


@router.get('/{identity}')
def detail(identity:str,response:Response,user=Depends(reader),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    first=service.root(db,user,identity);chain=service.chain(db,user,first)
    return {**service.present(db,user,chain[-1]),'history':[{'id':r.id,'revision':r.snapshot['revision'],'action':r.snapshot['action'],
        'source_ref':r.snapshot['source_ref'],'note':r.snapshot['note'],'occurred_on':r.snapshot['occurred_on']} for r in chain]}


@router.post('',status_code=201)
def create(body:service.CreateInput,response:Response,user=Depends(reader),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return commit(db,lambda:service.create(db,user,body))


@router.post('/{identity}/events')
def event(identity:str,body:service.EventInput,response:Response,user=Depends(reader),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return commit(db,lambda:service.transition(db,user,identity,body))
