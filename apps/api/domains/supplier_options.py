"""Minimal bounded supplier selection; no receipt/quality/cost aggregation."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import load_only

from ..security import actor, db_session, permissions
from ..workspace_models import Supplier
from ..services.search import contains_text
from .paged_lists import page, clean_search

router = APIRouter(prefix='/supplier-options', tags=['suppliers'])
FIELDS = ('id', 'name', 'status', 'version', 'lead_days', 'moq', 'pack_size')
Status = Literal['found', 'rfq', 'quoted', 'samples', 'evaluation', 'contract', 'active', 'blocked']


def reader(user=Depends(actor)):
    if not permissions(user) & {'suppliers.read', 'procurement.read'}:
        raise HTTPException(403, 'Нет доступа к выбору поставщика')
    return user


def selection(user):
    return select(Supplier).options(load_only(*(getattr(Supplier, key) for key in FIELDS), Supplier.created_at,
        raiseload=True)).where(Supplier.tenant_id == user['tenant_id'])


def present(row):
    return {key: getattr(row, key) for key in FIELDS}


@router.get('')
def options(response: Response, q: str | None = Query(None, min_length=1, max_length=120),
            status: Status | None = None, limit: int = Query(25, ge=1, le=100),
            cursor: str | None = Query(None, max_length=2048), user=Depends(reader), db=Depends(db_session)):
    q = clean_search(q)
    query = selection(user)
    if q is not None: query = query.where(contains_text(db, (Supplier.name,), q))
    if status is not None: query = query.where(Supplier.status == status)
    return page(db, user, 'supplier-options', query, Supplier, {'q': q, 'status': status}, limit, cursor,
        lambda rows: [present(row) for row in rows], response)


@router.get('/{identity}')
def resolve(response: Response, identity: str = Path(min_length=1, max_length=100),
            user=Depends(reader), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    row = db.scalar(selection(user).where(Supplier.id == identity))
    if row is None: raise HTTPException(404, 'Поставщик не найден')
    return present(row)
