"""P7 API: local drafts, previews, human confirmation and journal."""
from ...services.attention_rules import AttentionSignal
from datetime import date, datetime
from typing import Literal
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from ...security import actor, db_session
from ...services import mp_actions

Provider = Literal['wb', 'ozon', 'ym']
Kind = Literal['card_create', 'card_update', 'card_media', 'price', 'promo_join', 'promo_leave', 'review_reply',
               'question_answer', 'ads_minus', 'ads_cluster_bid', 'ads_campaign_pause']
Status = Literal['draft', 'confirmed', 'running', 'done', 'failed', 'verify_failed', 'cancelled', 'dry_run_ok',
                 'deferred', 'obsolete']
router = APIRouter(prefix='/actions', tags=['marketplace-actions'])


class Draft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    provider: Provider
    kind: Kind
    subject: str = Field(min_length=1, max_length=300, pattern=r'\S')
    payload: dict


class BatchDraft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    items: list[Draft] = Field(min_length=1, max_length=100)


class Version(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=2000)


class BatchConfirm(BaseModel):
    model_config = ConfigDict(extra='forbid')
    versions: dict[str, int] = Field(min_length=1, max_length=100)
    reason: str | None = Field(default=None, max_length=2000)
    bid_subset: bool | None = None


class Action(BaseModel):
    attention: AttentionSignal | None = None
    can_cancel: bool = False
    deferred_until: date | None = None
    returned_at: datetime | None = None
    id: str
    tenant_id: str
    provider: Provider
    kind: Kind
    subject: str
    payload: dict
    preview: dict
    request: dict
    status: Status
    response: dict
    error: str | None
    batch_id: str | None
    created_by: str
    confirmed_by: str | None
    created_at: datetime
    updated_at: datetime
    confirmed_at: datetime | None
    finished_at: datetime | None
    version: int


class Created(BaseModel):
    items: list[Action]
    batch_id: str | None


class Page(BaseModel):
    items: list[Action]
    next_cursor: str | None


@router.post('', response_model=Created, status_code=201)
def create(body: Draft | BatchDraft, user=Depends(actor), db=Depends(db_session)):
    return mp_actions.create(db, user, body.items if isinstance(body, BatchDraft) else [body])


@router.get('', response_model=Page)
def listing(status: Status | None = None, provider: Provider | None = None, kind: Kind | None = None,
            subject: str | None = Query(None, max_length=300), batch_id: str | None = Query(None, max_length=36),
            cursor: str | None = Query(None, max_length=2048), limit: int = Query(50, ge=1, le=100),
            user=Depends(actor), db=Depends(db_session)):
    return mp_actions.listing(db, user, status=status, provider=provider, kind=kind, subject=subject,
                              batch_id=batch_id, limit=limit, cursor=cursor)


@router.get('/{identity}', response_model=Action)
def detail(identity: str, user=Depends(actor), db=Depends(db_session)):
    return mp_actions.output(mp_actions.get(db, user, identity), db, user=user)


@router.post('/{identity}/confirm', response_model=Action)
def confirm(identity: str, body: Version, user=Depends(actor), db=Depends(db_session)):
    return mp_actions.confirm(db, user, identity, body.version, body.reason or '')


@router.post('/{identity}/cancel', response_model=Action)
def cancel(identity: str, body: Version, user=Depends(actor), db=Depends(db_session)):
    return mp_actions.cancel(db, user, identity, body.version)


@router.post('/batches/{batch_id}/confirm', response_model=Created)
def batch_confirm(batch_id: str, body: BatchConfirm, user=Depends(actor), db=Depends(db_session)):
    return mp_actions.confirm_batch(db, user, batch_id, body.versions, body.reason or '', bid_subset=body.bid_subset is True)
