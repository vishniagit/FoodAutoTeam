"""Additive paged reads; legacy sample write/CAS/idempotency contracts are unchanged."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import and_, or_
from ..models import SKU, now
from ..workspace_models import Supplier
from ..sample_models import SupplierSample as Sample
from ..security import db_session, permissions, require
from ..services.pagination import Cursor, CursorError, decode, encode, fingerprint, utc
from ..services.search import contains_text
from ..services import sample_reads as reads

router = APIRouter(tags=['sample-bounded-reads'])
Status = Literal['requested', 'shipped', 'received', 'evaluated', 'accepted', 'rejected']


def context(user, endpoint, filters, cursor, response):
    digest = fingerprint(endpoint, user['tenant_id'], user['id'], user['roles'], sorted(permissions(user)), filters)
    try: bookmark = decode(cursor, digest) if cursor is not None else None
    except CursorError as error: raise HTTPException(422, str(error)) from None
    response.headers['Cache-Control'] = 'no-store'
    return digest, bookmark, bookmark.as_of if bookmark else utc(now())


@router.get('/samples-page')
def page(response:Response, q:str|None=Query(None, min_length=1, max_length=120), status:Status|None=None,
    sku_id:str|None=Query(None, min_length=1, max_length=100), supplier_id:str|None=Query(None, min_length=1, max_length=100),
    limit:int=Query(25, ge=1, le=100), cursor:str|None=Query(None, max_length=2048),
    user=Depends(require('samples.read')), db=Depends(db_session)):
    if q is not None:
        q = q.strip()
        if not q: raise HTTPException(422, 'Введите непустой запрос')
    digest, bookmark, at = context(user, 'samples-page', {'q':q, 'status':status, 'sku_id':sku_id, 'supplier_id':supplier_id}, cursor, response)
    query = reads.query(user['tenant_id']).where(Sample.created_at <= at)
    if q is not None: query = query.where(contains_text(db, (Sample.id, SKU.code, SKU.name, Supplier.name), q))
    if status: query = query.where(Sample.status == status)
    if sku_id: query = query.where(Sample.sku_id == sku_id)
    if supplier_id: query = query.where(Sample.supplier_id == supplier_id)
    if bookmark: query = query.where(or_(Sample.created_at < bookmark.created_at, and_(Sample.created_at == bookmark.created_at, Sample.id < bookmark.identity)))
    rows = db.execute(query.order_by(Sample.created_at.desc(), Sample.id.desc()).limit(limit+1)).mappings().all()
    more = len(rows) > limit
    rows = rows[:limit]
    token = encode(Cursor(utc(rows[-1]['created_at']), rows[-1]['id'], at, digest)) if more else None
    return {'items':reads.present(db, user, rows), 'limit':limit, 'next_cursor':token, 'has_more':more,
        'as_of':at.isoformat(), 'cursor_signed':False, 'consistency':'created_at_upper_bound_current_rows_not_snapshot'}


@router.get('/sample-details/{identity}')
def detail(response:Response, identity:str=Path(min_length=1, max_length=100),
    user=Depends(require('samples.read')), db=Depends(db_session)):
    row = reads.detail(db, identity, user['tenant_id'])
    if row is None: raise HTTPException(404, 'Образец не найден')
    item = reads.evidence(reads.present(db, user, [row])[0])
    header = reads.history_header(db, identity, user['tenant_id'])
    if header is None: raise HTTPException(404, 'Образец не найден')
    if header['version'] != item['version']: raise HTTPException(409, 'Версия образца изменилась. Обновите карточку')
    item.update(history_state=reads.history_state(header), history_count=header['count'] if reads.history_state(header)=='available' else None)
    response.headers['Cache-Control'] = 'no-store'
    return item


@router.get('/sample-details/{identity}/history-page')
def history(response:Response, identity:str=Path(min_length=1, max_length=100), version:int=Query(ge=1),
    limit:int=Query(25, ge=1, le=100), cursor:str|None=Query(None, max_length=2048),
    user=Depends(require('samples.read')), db=Depends(db_session)):
    header = reads.history_header(db, identity, user['tenant_id'])
    if header is None: raise HTTPException(404, 'Образец не найден')
    if header['version'] != version: raise HTTPException(409, 'Версия образца изменилась. Обновите карточку и историю')
    digest, bookmark, at = context(user, 'sample-history', {'id':identity, 'version':version}, cursor, response)
    state = reads.history_state(header)
    if state != 'available': return {'items':[], 'state':state, 'count':None, 'has_more':False, 'next_cursor':None, 'version':version, 'limit':limit}
    query, ordinal = reads.history_query(db, user['tenant_id'], identity)
    query = query.where(Sample.version == version)
    if bookmark:
        try: before = int(bookmark.identity.removeprefix('ordinal:'))
        except ValueError: raise HTTPException(422, 'Некорректная страница истории') from None
        query = query.where(ordinal < before)
    rows = db.execute(query.order_by(ordinal.desc()).limit(limit+1)).mappings().all()
    current_header = reads.history_header(db, identity, user['tenant_id'])
    if current_header is None: raise HTTPException(404, 'Образец не найден')
    if current_header['version'] != version:
        raise HTTPException(409, 'Версия образца изменилась. Обновите карточку и историю')
    more = len(rows)>limit
    rows = rows[:limit]
    values = [reads.history_entry(row) for row in rows]
    if any(value is None for value in values):
        return {'items':[], 'state':'invalid_source', 'count':None, 'has_more':False, 'next_cursor':None, 'version':version, 'limit':limit}
    token = encode(Cursor(at, 'ordinal:'+str(rows[-1]['ordinal']), at, digest)) if more else None
    return {'items':values, 'state':'available', 'count':header['count'], 'has_more':more, 'next_cursor':token, 'version':version, 'limit':limit, 'as_of':at.isoformat(), 'cursor_signed':False}
