"""Commercial observations, internal decisions and immutable result evidence."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import IntegrityError

from ..security import db_session, require
from ..services import sales_decisions as service, sales_decision_metrics as metrics

router = APIRouter(prefix='/v2/sales/decisions', tags=['sales-decisions'])


@router.get('')
def overview(response:Response, since:date|None=None, until:date|None=None,
             provider:Literal['all','wb','ozon','ym']='all', user=Depends(require('sales.read')), db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    start,end=metrics.window(since,until)
    return metrics.observations(db,user,start,end,provider)


@router.get('/actions')
def actions(response:Response, limit:int=Query(25,ge=1,le=100), offset:int=Query(0,ge=0,le=100000),
            user=Depends(require('sales.read')), db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.listing(db,user,limit,offset)


@router.get('/actions/{identity}')
def detail(identity:str,response:Response,user=Depends(require('sales.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.present(db,user,service.root(db,user,identity),with_assessment=True)


def commit(db, result):
    try:
        value=result()
        db.commit()
        return value
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'Решение уже сохраняется; обновите историю и повторите с тем же ключом') from None


@router.post('/actions',status_code=201)
def create(body:service.CreateInput,response:Response,user=Depends(require('sales.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return commit(db,lambda:service.create(db,user,body))


@router.post('/actions/{identity}/events')
def event(identity:str,body:service.EventInput,response:Response,user=Depends(require('sales.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return commit(db,lambda:service.transition(db,user,identity,body))
