"""Additive metadata history and explicit single saved-scenario detail."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import load_only

from ..forecast_models import ForecastDecision
from ..security import db_session, require
from ..services.search import contains_text
from ..services.forecast_history import present_page
from .forecast_decisions import serialize
from .paged_lists import page, clean_search

router = APIRouter(tags=['forecast-decisions'])


@router.get('/forecast-decisions-page')
def history(response: Response, q: str | None = Query(None, min_length=1, max_length=120),
            status: Literal['draft', 'approved', 'rejected', 'deferred'] | None = None,
            sku_id: str | None = Query(None, min_length=1, max_length=100),
            limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
            user=Depends(require('procurement.read')), db=Depends(db_session)):
    q = clean_search(q)
    fields = ('id', 'tenant_id', 'title', 'sku_id', 'supplier_id', 'status', 'version', 'selected_quantity', 'created_at', 'algorithm_version')
    query = select(ForecastDecision).options(load_only(*(getattr(ForecastDecision, key) for key in fields),
        raiseload=True)).where(ForecastDecision.tenant_id == user['tenant_id'])
    if q is not None: query = query.where(contains_text(db, (ForecastDecision.title,), q))
    if status is not None: query = query.where(ForecastDecision.status == status)
    if sku_id is not None: query = query.where(ForecastDecision.sku_id == sku_id)
    return page(db, user, 'forecast-decisions-history', query, ForecastDecision,
        {'q': q, 'status': status, 'sku_id': sku_id}, limit, cursor,
        lambda records: present_page(db, user, records), response)


@router.get('/forecast-decisions/{identity}')
def detail(response: Response, identity: str = Path(min_length=1, max_length=100),
           user=Depends(require('procurement.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    row = db.scalar(select(ForecastDecision).where(ForecastDecision.tenant_id == user['tenant_id'], ForecastDecision.id == identity))
    if row is None: raise HTTPException(404, 'Сценарий не найден')
    return serialize(row, user)
