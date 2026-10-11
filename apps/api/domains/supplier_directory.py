"""Bounded operational supplier directory; legacy supplier writes stay unchanged."""
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import load_only
from ..security import db_session, require
from ..workspace_models import Supplier
from ..services.supplier_directory import FIELDS, present
from ..services.search import contains_text
from .paged_lists import clean_search, page
from .supplier_options import Status

router = APIRouter(tags=['suppliers'])


def selection(user):
    return select(Supplier).options(load_only(*(getattr(Supplier, key) for key in FIELDS),
        Supplier.created_at, raiseload=True)).where(Supplier.tenant_id == user['tenant_id'])


@router.get('/supplier-directory-page')
def directory(response: Response, q: str | None = Query(None, min_length=1, max_length=120),
              status: Status | None = None, limit: int = Query(25, ge=1, le=100),
              cursor: str | None = Query(None, max_length=2048),
              user=Depends(require('suppliers.read')), db=Depends(db_session)):
    q = clean_search(q)
    query = selection(user)
    if q is not None: query = query.where(contains_text(db, (Supplier.name, Supplier.country), q))
    if status is not None: query = query.where(Supplier.status == status)
    return page(db, user, 'supplier-directory', query, Supplier, {'q': q, 'status': status}, limit, cursor,
        lambda rows: present(db, user, rows), response)


@router.get('/supplier-directory/{identity}')
def detail(response: Response, identity: str = Path(min_length=1, max_length=100),
           user=Depends(require('suppliers.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    row = db.scalar(selection(user).where(Supplier.id == identity))
    if row is None: raise HTTPException(404, 'Поставщик не найден')
    return present(db, user, [row])[0]
