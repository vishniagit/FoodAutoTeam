"""Personal manual aggregate history; no automatic collection or cleanup."""
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from ..security import db_session, require
from ..services import dashboard_history as service

router = APIRouter(prefix='/dashboard-history', tags=['dashboard-history'])


class SaveSnapshot(BaseModel):
    model_config = ConfigDict(extra='forbid')
    idempotency_key: str = Field(min_length=8, max_length=100, pattern=r'^[A-Za-z0-9_.:-]+$')
    expected_source_hash: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')


@router.get('')
def history(response: Response, limit: int = Query(25, ge=1, le=100), user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return {'items': service.list_snapshots(db, user, limit), 'limit': limit}


@router.get('/latest')
def latest(response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    items = service.list_snapshots(db, user, 1)
    return {'snapshot': items[0] if items else None}


@router.get('/compare')
def comparison(response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return service.compare(db, user)


@router.post('')
def save(body: SaveSnapshot, response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return service.save(db, user, body.idempotency_key, body.expected_source_hash)
