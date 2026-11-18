"""Separate monthly P&L forms; existing finance and marketplace facts are untouched."""
from fastapi import APIRouter,Depends,HTTPException,Response,Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from datetime import date
from pydantic import BaseModel, Field, model_validator
from ..security import effective_roles, require,db_session
from ..pnl_schemas import PnlSave,PnlTransition,PnlArticleCreate,PnlArticleUpdate,PnlBudgetSave,PnlBudgetApprove,PnlForecastSave,PnlImportPreview
from ..pnl_models import PnlRevision as Revision
from ..services import pnl,pnl_articles,pnl_export,pnl_management
router=APIRouter(prefix='/pnl',tags=['monthly pnl'])


class NormalizationRequest(BaseModel):
    since: date
    until: date
    preview_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')

    @model_validator(mode='after')
    def bounded_period(self):
        if not 0 <= (self.until-self.since).days <= 730:
            raise ValueError('Период пересчёта должен быть от 1 дня до 2 лет')
        return self


def normalization_access(user):
    if not effective_roles(user).intersection({'head','admin'}):
        raise HTTPException(403,'Пересчёт источников доступен руководителю и администратору')


@router.post('/source-normalization/preview')
def normalization_preview(body:NormalizationRequest,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    from ..services import marketplace_normalization
    normalization_access(user)
    response.headers['Cache-Control']='no-store'
    return marketplace_normalization.preview(db,user['tenant_id'],body.since,body.until)


@router.post('/source-normalization/apply')
def normalization_apply(body:NormalizationRequest,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    from ..services import marketplace_normalization
    normalization_access(user)
    if body.preview_hash is None:raise HTTPException(422,'Сначала выполните предпросмотр пересчёта')
    response.headers['Cache-Control']='no-store'
    return persist(db,lambda:marketplace_normalization.apply(db,user,body.since,body.until,body.preview_hash))


def persist(db,operation):
    try:result=operation();db.commit();return result
    except IntegrityError:db.rollback();raise HTTPException(409,'Другой запрос изменил месяц; обновите данные') from None


@router.get('/articles')
def articles(response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return pnl_articles.catalog(db,user)


@router.get('/budget-import-sources')
def budget_import_sources(user=Depends(require('finance.write')),db=Depends(db_session)):
    from ..services.pnl_sales_import import sources
    return sources(db,user)


@router.post('/articles')
def create_article(body:PnlArticleCreate,user=Depends(require('finance.write')),db=Depends(db_session)):
    return persist(db,lambda:pnl_articles.create(db,user,body))


@router.patch('/articles/{id}')
def update_article(id:str,body:PnlArticleUpdate,user=Depends(require('finance.write')),db=Depends(db_session)):
    return persist(db,lambda:pnl_articles.update(db,user,id,body))


def download(content,media,name):
    return Response(content,media_type=media,headers={'Content-Disposition':f'attachment; filename="{name}"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


@router.get('/period')
def period(since:str,until:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return pnl.period(db,user,since,until)


@router.get('/period/export.xlsx',response_class=Response)
def period_xlsx(since:str,until:str,user=Depends(require('finance.read')),db=Depends(db_session)):
    data=pnl.period(db,user,since,until)
    return download(pnl_export.period_workbook(data),pnl_export.MIME,f"pnl-{data['since']}-{data['until']}.xlsx")


@router.get('/{month}/export.xlsx',response_class=Response)
def month_xlsx(month:str,user=Depends(require('finance.read')),db=Depends(db_session)):
    return download(pnl_export.month_workbook(pnl.report(db,user,month)),pnl_export.MIME,f'pnl-{month}.xlsx')


@router.get('/{month}/export.pdf',response_class=Response)
def month_pdf(month:str,user=Depends(require('finance.read')),db=Depends(db_session)):
    return download(pnl_export.month_pdf(pnl.report(db,user,month)),'application/pdf',f'pnl-{month}.pdf')


@router.put('/{month}/budget')
def save_budget(month:str,body:PnlBudgetSave,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return persist(db,lambda:pnl.save_budget(db,user,month,body))


@router.post('/{month}/budget/approve')
def approve_budget(month:str,body:PnlBudgetApprove,user=Depends(require('finance.write')),db=Depends(db_session)):
    return persist(db,lambda:pnl_management.approve_budget(db,user,month,body))


@router.get('/{month}/forecast')
def forecast(month:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return pnl.report(db,user,month)


@router.put('/{month}/forecast')
def save_forecast(month:str,body:PnlForecastSave,user=Depends(require('finance.write')),db=Depends(db_session)):
    return persist(db,lambda:pnl_management.save_forecast(db,user,month,body))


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


@router.get('/{month}/breakdown')
def breakdown(month:str,response:Response,code:str=Query(min_length=1,max_length=60),
              category:str|None=Query(default=None,min_length=1,max_length=120),
              offset:int=Query(default=0,ge=0,le=100000),limit:int=Query(default=50,ge=1,le=100),
              user=Depends(require('finance.read')),db=Depends(db_session)):
    from ..services import pnl_breakdown
    response.headers['Cache-Control']='no-store'
    return pnl_breakdown.breakdown(db,user,month,code,category=category,offset=offset,limit=limit)


@router.get('/{month}/product-plan')
def product_plan(month: str, revision_id: str, response: Response, user=Depends(require('finance.read')), db=Depends(db_session)):
    from ..services import product_economics
    response.headers['Cache-Control']='no-store'
    return product_economics.pnl_plan(db, user, month, revision_id)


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


@router.post('/{month}/validate', status_code=202)
def validate_month(month:str,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    from ..services import pnl_validation
    response.headers['Cache-Control']='no-store'
    return persist(db,lambda:pnl_validation.request(db,user,month))


@router.get('/{month}/validations')
def validations(month:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    from ..services import pnl_validation
    response.headers['Cache-Control']='no-store'
    return pnl_validation.history(db,user,month)
