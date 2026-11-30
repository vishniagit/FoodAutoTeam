"""Separate monthly P&L forms; existing finance and marketplace facts are untouched."""
from fastapi import APIRouter,Depends,HTTPException,Response
from sqlalchemy.exc import IntegrityError
from ..security import require,db_session
from ..pnl_schemas import PnlBudgetSave,PnlBudgetApprove,PnlImportPreview
from ..services import pnl,pnl_management
router=APIRouter(prefix='/pnl',tags=['monthly pnl'])
compat_router=APIRouter(prefix='/pnl',tags=['monthly pnl'])


def persist(db,operation):
    try:result=operation();db.commit();return result
    except IntegrityError:db.rollback();raise HTTPException(409,'Другой запрос изменил месяц; обновите данные') from None


@compat_router.get('/period')
def period(since:str,until:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return pnl.period(db,user,since,until)


@router.put('/{month}/budget')
def save_budget(month:str,body:PnlBudgetSave,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return persist(db,lambda:pnl.save_budget(db,user,month,body))


@router.post('/{month}/budget/approve')
def approve_budget(month:str,body:PnlBudgetApprove,user=Depends(require('finance.write')),db=Depends(db_session)):
    return persist(db,lambda:pnl_management.approve_budget(db,user,month,body))


@router.get('/{month}/changes')
def changes(month:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return pnl_management.changes(db,user,month)


@router.post('/{month}/import-preview')
def import_preview(month:str,body:PnlImportPreview,user=Depends(require('finance.write')),db=Depends(db_session)):
    return pnl_management.import_preview(db,user,month,body)


@router.get('/{month}')
def report(month:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return pnl.report(db,user,month)
