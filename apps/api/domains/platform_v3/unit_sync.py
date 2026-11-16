"""Reviewed unit workbook links and the shared synchronization registry."""
from decimal import Decimal
from typing import Any, Literal
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from ...security import db_session, require, permissions
from ...services import finance_sources, unit_sync
from ...domains.finance_sources import Sync, persist
from .ops_common import private_response, whole_assortment

router = APIRouter(tags=['platform-unit-sync'], dependencies=[Depends(private_response), Depends(whole_assortment)])


class LinkReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1)
    action: Literal['confirm', 'reject']
    sku_id: str | None = Field(None, max_length=64)
    factor: Decimal = Field(default=Decimal(1), gt=0, le=1000000, max_digits=18, decimal_places=6)


@router.get('/finance/unit-links', response_model=dict[str, Any])
def links(user=Depends(require('finance.read')), db=Depends(db_session)):
    return unit_sync.listing(db, user)


@router.patch('/finance/unit-links/{identity}', response_model=dict[str, Any])
def review(identity: str, body: LinkReview, user=Depends(require('finance.write')), db=Depends(db_session)):
    return persist(db, lambda: unit_sync.review_link(db, user, identity, body))


@router.get('/finance/unit-links/{identity}/history', response_model=dict[str, Any])
def history(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    return unit_sync.history(db, user, identity)


@router.get('/settings/synchronizations', response_model=dict[str, Any])
def synchronizations(user=Depends(require('integrations.read')), db=Depends(db_session)):
    # No payroll-derived source names, URLs or run summaries for other roles.
    from ...services.cash_ledger import can_payroll
    if 'finance.read' not in permissions(user) or not can_payroll(db, user): return {'items': []}
    return finance_sources.list_sources(db, user)


@router.post('/finance/linked-sources/{identity}/sync', status_code=202, response_model=dict[str, Any])
def sync(identity: str, body: Sync, user=Depends(require('finance.write')), db=Depends(db_session)):
    return persist(db, lambda: finance_sources.request_sync(db, user, identity, body))


@router.get('/finance/linked-sources/{identity}/runs', response_model=dict[str, Any])
def runs(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    source = finance_sources.owned(db, user['tenant_id'], identity)
    finance_sources.private_access(db, user, source)
    return finance_sources.list_runs(db, user, identity)


@router.get('/finance/source-runs/{identity}', response_model=dict[str, Any])
def preview(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    return finance_sources.preview(db, user, identity)


