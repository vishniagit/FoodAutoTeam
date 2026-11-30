"""Workspace sales, stock, feedback and administration readouts."""
from ..security import effective_roles
from datetime import date
from typing import Literal
from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..security import db_session, require, permissions
from ..models import SKU, Task
from ..services import workspace_v2 as read
from ..services.operations import claim
from ..services.audit import log
from ..services.report_cache import cached
from .workspace_v2_router import router


@router.get('/sales/overview')
def sales_overview(since:date|None=None,until:date|None=None,provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('marketplace_reports.read')),db=Depends(db_session)):
    from ..services import money_v2
    start,end=read.period(since,until)
    return money_v2.sales(db,user,start,end,provider)


@router.get('/sales/abc')
def sales_abc(days:int=Query(90,ge=7,le=365),user=Depends(require('marketplace_reports.read')),db=Depends(db_session)):
    from ..services import abc_v2
    return cached(db,user,'abc',lambda:abc_v2.report(db,user,days),days)


@router.get('/sales/geo')
def sales_geo(days:int=Query(30,ge=7,le=365),sku:str|None=Query(None,max_length=128),user=Depends(require('marketplace_reports.read')),db=Depends(db_session)):
    from ..services import geo_v2
    return geo_v2.report(db,user,days,sku)


@router.get('/sales/month')
def sales_month(user=Depends(require('marketplace_reports.read')),db=Depends(db_session)):
    from ..services import month_v2
    return cached(db,user,'month',lambda:month_v2.report(db,user))


@router.get('/sales/funnel')
def sales_funnel(provider:Literal['wb','ozon']='wb',user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import funnel_v2
    return funnel_v2.overview(db,user,provider)


@router.get('/sales/price-effect')
def sales_price_effect(sku:str|None=Query(None,max_length=128),user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import price_effect_v2
    if sku and not db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku)):raise HTTPException(404,'Товар не найден')
    return cached(db,user,'price-effect',lambda:price_effect_v2.report(db,user,sku),sku)


@router.get('/sales/trends')
def sales_trends(since:date|None=None,until:date|None=None,provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import calc_settings, trends_v2
    start,end=trends_v2.period(since,until,calc_settings.get(db,user['tenant_id'],'trends.period_days',provider))
    return cached(db,user,'trends',lambda:trends_v2.report(db,user,start,end,provider),str(start),str(end),provider)


@router.get('/sales/channels')
def sales_channels(user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import channels_v2
    return cached(db,user,'channels',lambda:channels_v2.report(db,user))


@router.get('/team/rules')
def team_rules(user=Depends(require('tasks.read')),db=Depends(db_session)):
    from ..services import task_rules_v2
    return task_rules_v2.report(db,user)


@router.get('/supply/wb')
def supply_wb(days:int|None=Query(None,ge=1,le=180),user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import calc_settings, wb_stock_v2
    default=calc_settings.get(db,user['tenant_id'],'stock.wb_ship_days','wb')
    if days is not None and days not in (*wb_stock_v2.DAYS,default):raise HTTPException(422,'Выберите доступный горизонт запаса WB')
    return cached(db,user,'supply-wb',lambda:wb_stock_v2.report(db,user,days),days)


@router.get('/supply/turnover')
def supply_turnover(user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import turnover_v2
    return cached(db,user,'turnover',lambda:turnover_v2.report(db,user))


@router.get('/supply/stuck')
def supply_stuck(user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import stuck_v2
    return cached(db,user,'stuck',lambda:stuck_v2.report(db,user))


@router.get('/supply/stock')
def supply_stock(provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import stock_v2
    return stock_v2.overview(db,user,provider)


@router.get('/supply/ozon-plan')
def supply_ozon_plan(days:int=28,user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import shipments_v2
    if days not in shipments_v2.DAYS:raise HTTPException(422,'Запас: 14, 28 или 42 дня')
    return shipments_v2.plan(db,user,days)


@router.get('/sales/signals')
def sales_signals(user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import signals_v2
    return signals_v2.overview(db,user)


@router.get('/sales/prices/index')
def sales_price_index(user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import prices_v2
    return prices_v2.competition(db,user)


@router.get('/sales/prices')
def sales_prices(sku_id:str|None=Query(None,max_length=100),provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import prices_v2
    result=prices_v2.overview(db,user,provider)
    if sku_id:result['items']=[i for i in result['items'] if i['id']==sku_id]
    return result


@router.get('/me/brief')
def morning_brief(user=Depends(require('tasks.read')),db=Depends(db_session)):
    from ..services import brief_v2
    return brief_v2.brief(db,user)


@router.get('/sales/reviews')
def sales_reviews(provider:Literal['all','wb','ozon','ym']='all',since:date|None=None,until:date|None=None,user=Depends(require('reviews.read')),db=Depends(db_session)):
    from ..services import reviews_v2
    if since or until: since,until=read.period(since,until)
    return reviews_v2.overview(db,user,provider,since,until)


@router.get('/sales/prices/{sku_id}/preview')
def price_preview(sku_id:str,user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import price_preview_v2
    return price_preview_v2.preview(db,user,sku_id)


class PriceChangeTask(BaseModel):
    provider:Literal['wb','ozon']
    price:int=Field(ge=1,le=1000000)
    note:str=Field(default='',max_length=300)


@router.post('/sales/prices/{sku_id}/task')
def price_change_task(sku_id:str,body:PriceChangeTask,user=Depends(require('sales.write')),db=Depends(db_session)):
    """The site never sets prices on a marketplace: it hands the change to a person."""
    from ..services import price_preview_v2
    from ..domains.growth import scrub
    task=price_preview_v2.change_task(db,user,sku_id,body.provider,body.price,scrub(body.note.strip()))
    db.commit()
    return {'task_id':task.id,'title':task.title,'external_writes':0}


@router.get('/sales/promos')
def sales_promos(provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import promos_v2
    return promos_v2.overview(db,user,provider)


@router.get('/sales/ads')
def sales_ads(provider:Literal['all','wb','ozon','ym']='all',since:date|None=None,until:date|None=None,user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import ads_v2
    if since or until: since,until=read.period(since,until)
    return ads_v2.overview(db,user,provider,since,until)


@router.get('/sales/reviews/questions')
def sales_questions(provider:Literal['all','wb','ozon','ym']='all',since:date|None=None,until:date|None=None,user=Depends(require('reviews.read')),db=Depends(db_session)):
    from ..services import questions_v2
    if since or until: since,until=read.period(since,until)
    return questions_v2.overview(db,user,provider,since,until)


@router.get('/sales/reviews/insights')
def sales_review_insights(user=Depends(require('reviews.read')),db=Depends(db_session)):
    from ..services import review_insights_v2
    return review_insights_v2.overview(db,user)


def template_dict(t):
    return {'code':t.code,'title':t.title,'text':t.text,'active':t.active,'version':t.version}


@router.get('/sales/review-templates')
def review_templates(user=Depends(require('reviews.read')),db=Depends(db_session)):
    from ..services.review_replies_v2 import templates
    return {'items':[template_dict(t) for t in templates(db,user['tenant_id'])],'placeholders':['{товар}']}


class ReplyTemplateBody(BaseModel):
    version:int=Field(ge=0)
    title:str=Field(min_length=3,max_length=200)
    text:str=Field(min_length=10,max_length=4000)
    active:bool=True


@router.put('/sales/review-templates/{code}')
def save_review_template(code:str,body:ReplyTemplateBody,user=Depends(require('reviews.write')),db=Depends(db_session)):
    from ..services.review_replies_v2 import DEFAULTS
    from ..workspace_v2_models import WorkspaceReplyTemplate as Template
    from ..domains.growth import scrub
    row=db.scalar(select(Template).where(Template.tenant_id==user['tenant_id'],Template.code==code))
    if row is None:
        # A default template is stored on its first edit.
        if code not in {c for c,_,_ in DEFAULTS}:raise HTTPException(404,'Шаблон не найден')
        if body.version!=0:raise HTTPException(409,'Шаблон изменён. Обновите страницу')
        row=Template(tenant_id=user['tenant_id'],code=code,version=1);db.add(row)
    else:claim(db,row,body.version)
    row.title,row.text,row.active=body.title.strip(),scrub(body.text.strip()),body.active
    log(db,user,'review.template_saved',{'code':code,'version':row.version,'active':row.active})
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Шаблон уже сохранил другой пользователь')
    return template_dict(row)


class ReviewAnswered(BaseModel):
    version:int=Field(ge=1)
    text:str=Field(default='',max_length=4000)


@router.post('/sales/reviews/{review_id}/answered')
def review_answered(review_id:str,body:ReviewAnswered,user=Depends(require('reviews.write')),db=Depends(db_session)):
    """The manager answered in the marketplace cabinet; the site sends nothing."""
    from ..workspace_models import Review
    from ..domains.growth import scrub
    review=db.scalar(select(Review).where(Review.id==review_id,Review.tenant_id==user['tenant_id']))
    if not review:raise HTTPException(404,'Отзыв не найден')
    if review.status not in ('new','draft','escalated'):raise HTTPException(409,'На отзыв уже ответили')
    claim(db,review,body.version)
    if body.text.strip():review.draft=scrub(body.text.strip())
    review.status='answered'
    log(db,user,'review.answered_in_cabinet',{'id':review.id,'safety_flag':review.safety_flag,'external_writes':0})
    db.commit()
    return {'id':review.id,'status':review.status,'version':review.version}


@router.get('/settings/audit')
def settings_audit(people:bool=True,area:str|None=None,days:int=Query(30,ge=1,le=365),q:str|None=Query(None,max_length=120),before:str|None=Query(None,max_length=40),user=Depends(require('audit.read')),db=Depends(db_session)):
    """The action log in words: who changed what and when."""
    from ..services import audit_v2
    return audit_v2.listing(db,user,people,area,days,q,before)


@router.get('/settings/overview')
def settings_overview(user=Depends(require('integrations.read')),db=Depends(db_session)):
    from ..services import settings_v2
    return settings_v2.overview(db,user)


# Sections of the permission table as an owner reads them, in screen order.
ACCESS_AREAS=[('catalog','Товары и карточки'),('content','Контент карточек'),('design','Дизайн и упаковка'),('ideas','Идеи и новинки'),
    ('sales','Продажи, цены, реклама'),('marketing','Маркетинг'),('marketplace_reports','Отчёты маркетплейсов'),('reviews','Отзывы и вопросы'),('crm','Покупатели'),
    ('procurement','Закупки и склад'),('suppliers','Поставщики'),('samples','Образцы'),('compliance','Документы качества'),
    ('finance','Финансы'),('tasks','Задачи'),('team','Команда'),('automation','Автоматизация'),('integrations','Подключения'),('audit','Журнал изменений')]


@router.get('/settings/roles')
def settings_roles(user=Depends(require('team.write')),db=Depends(db_session)):
    """What each role sees and changes, from the permission table itself."""
    from ..security import ROLES,PERMISSIONS
    from ..workspace_models import Employee
    people=list(db.scalars(select(Employee).where(Employee.tenant_id==user['tenant_id'],Employee.active.is_(True))))
    roles=[{'role':code,'name':name,'people':sum(1 for e in people if code in (e.roles or [])),
            'areas':{key:'write' if key+'.write' in PERMISSIONS[code] else 'read' if key+'.read' in PERMISSIONS[code] else None for key,_ in ACCESS_AREAS},
            'approves':'tasks.approve' in PERMISSIONS[code] or 'approvals.decide' in PERMISSIONS[code]} for code,name in ROLES.items()]
    from ..services.access_readiness import overview as access_setup
    return {'areas':[{'key':k,'name':n} for k,n in ACCESS_AREAS],'roles':roles, 'authentication':access_setup()}


@router.get('/sales/clients')
def sales_clients(user=Depends(require('crm.read')),db=Depends(db_session)):
    """Customers and deals by stage with the history and next step."""
    from ..services import crm_v2
    return crm_v2.listing(db,user)


@router.get('/settings/digest')
def settings_digest(user=Depends(require('notifications.read')),db=Depends(db_session)):
    """Morning digest preview: every role for those who configure automation, otherwise one's own roles."""
    from ..security import ROLES,permissions
    from ..services import morning_v2
    roles=list(ROLES) if 'automation.write' in permissions(user) else [r for r in ROLES if r in effective_roles(user)]
    return morning_v2.overview(db,user,roles)


@router.get('/team/workload')
def team_workload(user=Depends(require('tasks.read')),db=Depends(db_session)):
    from ..services import workload_v2
    return workload_v2.overview(db,user)


@router.get('/team/roles')
def team_roles(user=Depends(require('team.read')),db=Depends(db_session)):
    """Open work per role queue and who covers it."""
    from ..security import ROLES
    from ..workspace_models import Employee
    from ..models import now
    from ..services.sla import utc
    tenant=user['tenant_id'];current=now()
    people=[e for e in db.scalars(select(Employee).where(Employee.tenant_id==tenant,Employee.active.is_(True)).order_by(Employee.name))]
    tasks=list(db.scalars(select(Task).where(Task.tenant_id==tenant,Task.status.not_in(('done','cancelled')))))
    rows=[]
    for code,name in ROLES.items():
        mine=[t for t in tasks if t.role==code]
        rows.append({'role':code,'name':name,'open':len(mine),'overdue':sum(1 for t in mine if t.due_at and utc(t.due_at)<current),
                     'automatic':sum(1 for t in mine if t.source!='manual'),'people':[e.name for e in people if code in (e.roles or [])]})
    rows.sort(key=lambda r:(-r['open'],r['name']))
    return {'roles':rows,'people':len(people),'can_manage':'team.write' in permissions(user)}
