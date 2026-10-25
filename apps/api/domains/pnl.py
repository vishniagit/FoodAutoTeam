"""Separate monthly P&L forms; existing finance and marketplace facts are untouched."""
from fastapi import APIRouter,Depends,HTTPException,Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..security import require,db_session
from ..pnl_schemas import PnlSave,PnlTransition,PnlArticleCreate,PnlArticleUpdate
from ..pnl_models import PnlRevision as Revision
from ..services import pnl,pnl_articles
router=APIRouter(prefix='/pnl',tags=['monthly pnl'])


def persist(db,operation):
    try:result=operation();db.commit();return result
    except IntegrityError:db.rollback();raise HTTPException(409,'Другой запрос изменил месяц; обновите данные') from None


@router.get('/articles')
def articles(response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return pnl_articles.catalog(db,user)


@router.post('/articles')
def create_article(body:PnlArticleCreate,user=Depends(require('finance.write')),db=Depends(db_session)):
    return persist(db,lambda:pnl_articles.create(db,user,body))


@router.patch('/articles/{id}')
def update_article(id:str,body:PnlArticleUpdate,user=Depends(require('finance.write')),db=Depends(db_session)):
    return persist(db,lambda:pnl_articles.update(db,user,id,body))


@router.get('/{month}')
def report(month:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return pnl.report(db,user,month)


@router.put('/{month}')
def save(month:str,body:PnlSave,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return persist(db,lambda:pnl.save(db,user,month,body))


@router.post('/{month}/close')
def close(month:str,body:PnlTransition,user=Depends(require('finance.write')),db=Depends(db_session)):
    return persist(db,lambda:pnl.transition(db,user,month,body,'close'))


@router.post('/{month}/reopen')
def reopen(month:str,body:PnlTransition,user=Depends(require('finance.write')),db=Depends(db_session)):
    return persist(db,lambda:pnl.transition(db,user,month,body,'reopen'))


@router.get('/{month}/history')
def history(month:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    start,_=pnl.month_dates(month);book=pnl.owned(db,user['tenant_id'],start)
    response.headers['Cache-Control']='no-store'
    if not book:return {'items':[]}
    rows=db.scalars(select(Revision).where(Revision.tenant_id==user['tenant_id'],Revision.month_id==book.id).order_by(Revision.version.desc()).limit(50))
    return {'items':[{'id':r.id,'version':r.version,'action':r.action,'reason':r.reason,'created_at':r.created_at,'snapshot':r.snapshot if pnl.digest(r.snapshot)==r.fingerprint else None} for r in rows]}
