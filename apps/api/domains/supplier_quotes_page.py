"""Additive bounded manual quotes with no full catalog or supplier directory."""
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import load_only
from ..models import SKU
from ..workspace_models import Quote, Supplier
from ..security import db_session, require
from ..services.search import contains_text
from ..services.supplier_quote_page import FIELDS, labeled, present
from .paged_lists import clean_search, page

router = APIRouter(tags=['suppliers'])


@router.get('/supplier-quotes-page')
def quotes(response: Response, q: str | None = Query(None, min_length=1, max_length=120),
           supplier_id: str | None = Query(None, min_length=1, max_length=100),
           sku_id: str | None = Query(None, min_length=1, max_length=100),
           limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
           user=Depends(require('suppliers.read')), db=Depends(db_session)):
    q = clean_search(q)
    query = select(Quote).options(load_only(*(getattr(Quote, key) for key in FIELDS), raiseload=True)).where(Quote.tenant_id == user['tenant_id'])
    if q is not None:
        query = labeled(query, user['tenant_id']).where(contains_text(db, (Supplier.name, SKU.name, SKU.code), q))
    if supplier_id is not None: query = query.where(Quote.supplier_id == supplier_id)
    if sku_id is not None: query = query.where(Quote.sku_id == sku_id)
    return page(db, user, 'supplier-quotes', query, Quote, {'q': q, 'supplier_id': supplier_id, 'sku_id': sku_id},
        limit, cursor, lambda rows: present(db, user, rows), response)
