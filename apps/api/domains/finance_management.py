from datetime import date
from fastapi import APIRouter,Depends,Query,Response
from ..security import require,db_session
from ..services import finance_management as service
from ..services.marketplace_reports import today

router=APIRouter(prefix='/v2/finance/management',tags=['management-finance'])


@router.get('/cash-calendar')
def calendar(response:Response,since:date|None=None,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.cash_calendar(db,user,since or today())


@router.get('/expenses')
def expenses(response:Response,since:date=Query(),until:date=Query(),user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.execution(db,user,since,until)
