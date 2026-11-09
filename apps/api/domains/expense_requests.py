"""Financial expense workflow; no bank execution or external requests."""
from typing import Literal
from fastapi import APIRouter,Depends,Query,Response,HTTPException
from sqlalchemy.exc import IntegrityError
from ..security import db_session,require
from ..expense_schemas import Create,Edit,Action,ReasonAction,Payment
from ..services import expense_requests as service

router=APIRouter(prefix='/v2/finance/expense-requests',tags=['expense-requests'])


def commit(db,operation):
    try:result=operation();db.commit();return result
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Расход изменяется параллельно; перечитайте его и повторите тот же запрос') from None


@router.get('/options')
def options(response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.options(db,user)


@router.get('/payment-options')
def payment_options(response:Response,request_id:str|None=Query(None,max_length=100),q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=100000),
    user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.payment_options(db,user,request_id,q,offset)


@router.get('')
def listing(response:Response,status:Literal['draft','submitted','approved','rejected','confirmed','cancelled']|None=None,
    offset:int=Query(0,ge=0,le=100000),limit:int=Query(25,ge=1,le=100),user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.listing(db,user,status,offset,limit)


@router.post('',status_code=201)
def create(body:Create,user=Depends(require('finance.write')),db=Depends(db_session)):
    return commit(db,lambda:service.create(db,user,body))


@router.get('/{identity}')
def detail(identity:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.present(db,user,service.owned(db,user,identity))


@router.get('/{identity}/history')
def history(identity:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.history(db,user,identity)


@router.patch('/{identity}')
def edit(identity:str,body:Edit,user=Depends(require('finance.write')),db=Depends(db_session)):
    return commit(db,lambda:service.edit(db,user,identity,body))


@router.post('/{identity}/submit')
def submit(identity:str,body:Action,user=Depends(require('finance.write')),db=Depends(db_session)):
    return commit(db,lambda:service.action(db,user,identity,body,'submitted'))


@router.post('/{identity}/confirm')
def confirm(identity:str,body:ReasonAction,user=Depends(require('finance.write')),db=Depends(db_session)):
    return commit(db,lambda:service.action(db,user,identity,body,'confirmed'))


@router.post('/{identity}/cancel')
def cancel(identity:str,body:ReasonAction,user=Depends(require('finance.write')),db=Depends(db_session)):
    return commit(db,lambda:service.action(db,user,identity,body,'cancelled'))


@router.post('/{identity}/payments')
def payment(identity:str,body:Payment,user=Depends(require('finance.write')),db=Depends(db_session)):
    return commit(db,lambda:service.allocate(db,user,identity,body))


@router.post('/{identity}/payments/{allocation_id}/unallocate')
def unallocate(identity:str,allocation_id:str,body:ReasonAction,user=Depends(require('finance.write')),db=Depends(db_session)):
    return commit(db,lambda:service.unallocate(db,user,identity,allocation_id,body))
