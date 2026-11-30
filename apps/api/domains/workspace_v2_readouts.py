"""Workspace sales, stock, feedback and administration readouts."""
from datetime import date
from typing import Literal
from fastapi import Depends, HTTPException, Query
from sqlalchemy import select
from ..security import db_session, require
from ..models import SKU
from ..services import workspace_v2 as read
from ..services.report_cache import cached
from .workspace_v2_router import router


@router.get('/sales/overview')
def sales_overview(since:date|None=None,until:date|None=None,provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('marketplace_reports.read')),db=Depends(db_session)):
    from ..services import money_v2
    start,end=read.period(since,until)
    return money_v2.sales(db,user,start,end,provider)


def sales_abc(days:int=Query(90,ge=7,le=365),user=Depends(require('marketplace_reports.read')),db=Depends(db_session)):
    from ..services import abc_v2
    return cached(db,user,'abc',lambda:abc_v2.report(db,user,days),days)


@router.get('/sales/month')
def sales_month(user=Depends(require('marketplace_reports.read')),db=Depends(db_session)):
    from ..services import month_v2
    return cached(db,user,'month',lambda:month_v2.report(db,user))


def sales_funnel(provider:Literal['wb','ozon']='wb',user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import funnel_v2
    return funnel_v2.overview(db,user,provider)


def sales_price_effect(sku:str|None=Query(None,max_length=128),user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import price_effect_v2
    if sku and not db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku)):raise HTTPException(404,'Товар не найден')
    return cached(db,user,'price-effect',lambda:price_effect_v2.report(db,user,sku),sku)


def sales_trends(since:date|None=None,until:date|None=None,provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import calc_settings, trends_v2
    start,end=trends_v2.period(since,until,calc_settings.get(db,user['tenant_id'],'trends.period_days',provider))
    return cached(db,user,'trends',lambda:trends_v2.report(db,user,start,end,provider),str(start),str(end),provider)


def sales_channels(user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import channels_v2
    return cached(db,user,'channels',lambda:channels_v2.report(db,user))


def supply_wb(days:int|None=Query(None,ge=1,le=180),user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import calc_settings, wb_stock_v2
    default=calc_settings.get(db,user['tenant_id'],'stock.wb_ship_days','wb')
    if days is not None and days not in (*wb_stock_v2.DAYS,default):raise HTTPException(422,'Выберите доступный горизонт запаса WB')
    return cached(db,user,'supply-wb',lambda:wb_stock_v2.report(db,user,days),days)


def supply_turnover(user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import turnover_v2
    return cached(db,user,'turnover',lambda:turnover_v2.report(db,user))


def supply_stuck(user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import stuck_v2
    return cached(db,user,'stuck',lambda:stuck_v2.report(db,user))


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
