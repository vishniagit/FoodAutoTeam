"""Fulfillment review registry; permissions match existing warehouse operations."""
from typing import Any, Literal
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from ...security import db_session, require
from ...services import fulfillment
from .ops_common import private_response, whole_assortment

router = APIRouter(tags=['platform-fulfillment'], dependencies=[Depends(private_response), Depends(whole_assortment)])


class Change(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str
    version: int = Field(ge=1)
    action: Literal['confirm', 'reject']
    proposal: fulfillment.Proposal | None = None


class Review(BaseModel):
    model_config = ConfigDict(extra='forbid')
    items: list[Change] = Field(min_length=1, max_length=200)


class NewArticle(BaseModel):
    model_config = ConfigDict(extra='forbid')
    code: str = Field(min_length=1, max_length=64)


@router.post('/supply/fulfillment/articles', response_model=dict[str, Any])
def prepare_article(body: NewArticle, user=Depends(require('procurement.write')), db=Depends(db_session)):
    value = fulfillment.prepare_article(db, user, body.code)
    db.commit()
    return value


@router.get('/supply/fulfillment', response_model=dict[str, Any])
def listing(kind: Literal['', 'article', 'kit'] = '',
            status: Literal['', 'pending', 'confirmed_claude', 'confirmed_human', 'rejected'] = '',
            confidence: Literal['', 'high', 'medium', 'low'] = '',
            user=Depends(require('procurement.read')), db=Depends(db_session)):
    return fulfillment.listing(db, user['tenant_id'], kind=kind, status=status, confidence=confidence)


@router.post('/supply/fulfillment/review', response_model=dict[str, Any])
def review(body: Review, user=Depends(require('procurement.write')), db=Depends(db_session)):
    fulfillment.review(db, user, body.items)
    db.commit()
    return {'updated': len(body.items)}


@router.get('/supply/fulfillment/{identity}/history', response_model=dict[str, Any])
def history(identity: str, user=Depends(require('procurement.read')), db=Depends(db_session)):
    return fulfillment.history(db, user['tenant_id'], identity)
