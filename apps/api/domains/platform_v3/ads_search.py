"""MS3 data served exclusively from completed local captures."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from ...ads_search_schemas import AdsDetail, ClusterSearchReport, SearchReport
from ...security import db_session, require
from ...services import ads_search, platform_core as core

router = APIRouter(prefix='/sales', tags=['ads-search'])


@router.get('/ads/detail', response_model=AdsDetail)
def ads_detail(period: str = '30d', provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all',
               account_id: str | None = Query(None, max_length=120),
               campaign_id: str | None = Query(None, max_length=120),
               sku: str | None = Query(None, max_length=120),
               compare: Literal['previous_period', 'previous_year', 'none'] = 'none',
               user=Depends(require('sales.read')), db=Depends(db_session)):
    core.authorize(user, 'sales.read')
    if (campaign_id and not account_id) or (sku and not campaign_id):
        raise HTTPException(422, 'Выберите кабинет и кампанию')
    return ads_search.advertising(db, user, core.period(period, db, user), provider, account_id, campaign_id, sku, compare)


@router.get('/search-clusters', response_model=ClusterSearchReport)
def search_clusters(period: str = Query('30d', max_length=32),
                    account_id: str | None = Query(None, max_length=120),
                    sku: str | None = Query(None, max_length=120),
                    subject: str | None = Query(None, max_length=200),
                    campaign_id: str | None = Query(None, max_length=120),
                    term: str | None = Query(None, max_length=4000),
                    offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100),
                    user=Depends(require('sales.read')), db=Depends(db_session)):
    core.authorize(user, 'sales.read')
    if term and not (account_id and sku and campaign_id):
        raise HTTPException(422, 'Для динамики выберите кабинет, кампанию и SKU')
    return ads_search.cluster_search(db, user, core.period(period), account_id, sku, subject, campaign_id, term, offset, limit)


@router.get('/search-queries', response_model=SearchReport)
def search_queries(period: str | None = None,
                   account_id: str | None = Query(None, max_length=120),
                   sku: str | None = Query(None, max_length=120),
                   subject: str | None = Query(None, max_length=200),
                   term: str | None = Query(None, max_length=4000),
                   offset: int = Query(0, ge=0, le=100000), limit: int = Query(100, ge=1, le=100),
                   user=Depends(require('sales.read')), db=Depends(db_session)):
    core.authorize(user, 'sales.read')
    if term and not (account_id and sku):
        raise HTTPException(422, 'Для динамики выберите кабинет и SKU')
    window = core.period(period, db, user) if period else None
    return ads_search.search_report(db, user, window, account_id, sku, subject, term, offset, limit)
