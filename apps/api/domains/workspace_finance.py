"""Financial workspace routes, preserving the established /v2 wire contracts.

Included by workspace_v2.router; legacy ledger, OPEX and payment command routers
keep their existing ownership. This module only isolates the financial workspace.
"""

from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, ConfigDict
from ..services.wb_finance_import import Manifest as WbImportManifest
from sqlalchemy import select
from ..security import db_session, require
from ..services import workspace_v2 as read
from ..services.report_cache import cached
from ..services.payout_register_v2 import Received as PayoutReceived  # noqa: F401 -- used by the platform finance API

router = APIRouter()
compat_router = APIRouter()



@compat_router.get("/finance/overview")
def finance_overview(
    since: date | None = None,
    until: date | None = None,
    provider: Literal['all','wb','ozon','ym'] = 'all',
    user=Depends(require("finance.read")),
    db=Depends(db_session),
):
    from ..services import money_v2

    start, end = read.period(since, until)
    return money_v2.finance(db, user, start, end, provider=provider)




@router.get("/finance/supplier-payments")
def finance_supplier_payments(
    order_id: str | None = Query(None, max_length=100),
    offset: int = Query(0, ge=0, le=100000),
    limit: int = Query(100, ge=1, le=100),
    user=Depends(require("tasks.read")),
    db=Depends(db_session),
):
    """Payment schedules of approved supplier orders: paid, due and late."""
    from ..services import supplier_payments_v2

    return supplier_payments_v2.listing(db, user, order_id, offset, limit)


def finance_ozon_fees(user=Depends(require("finance.read")), db=Depends(db_session)):
    from ..services import ozon_fees_v2

    return cached(db, user, "ozon-fees", lambda: ozon_fees_v2.report(db, user))


def wb_filters(
    since: date | None = None, until: date | None = None,
    report: str | None = Query(None, max_length=180),
    currency: str = Query('RUB', pattern=r'^[A-Z]{3}$'),
    account_id: str | None = Query(None, max_length=64),
):
    return {'since': since, 'until': until, 'report': report, 'currency': currency, 'account_id': account_id}


@router.get('/finance/wb')
def finance_wb(filters=Depends(wb_filters), user=Depends(require('finance.read')), db=Depends(db_session)):
    from ..services import wb_finance_v2
    return wb_finance_v2.overview(db, user, **filters)


@router.get('/finance/wb/operations')
def finance_wb_operations(
    filters=Depends(wb_filters), q: str = Query('', max_length=200),
    category: str = Query('', pattern=r'^(commission|acquiring|logistics|storage|acceptance|penalties|ads|loyalty|other|compensation)?$'),
    offset: int = Query(0, ge=0, le=1000000), limit: int = Query(50, ge=1, le=100),
    user=Depends(require('finance.read')), db=Depends(db_session),
):
    from ..services import wb_finance_v2
    return wb_finance_v2.journal(db, user, q=q, category=category, offset=offset, limit=limit, **filters)


@router.get("/finance/payouts/register")
def finance_payout_register(
    user=Depends(require("finance.read")), db=Depends(db_session)
):
    """Closed payout periods with what arrived in the bank and how it was reconciled."""
    from ..services import payout_register_v2

    return payout_register_v2.listing(db, user)


class WbImportRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    manifest: WbImportManifest
    filename: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=14*1024*1024)
    preview_hash: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')


def wb_import_file(body):
    import base64
    try: return base64.b64decode(body.content, validate=True)
    except ValueError: raise HTTPException(422, 'Повреждён файл.') from None


@router.post('/finance/wb/import/preview')
def wb_import_preview(body: WbImportRequest, response: Response, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ..services import wb_finance_import
    response.headers['Cache-Control']='no-store'
    _, preview=wb_finance_import.validate(db,user,body.manifest,wb_import_file(body),body.filename)
    return preview


@router.post('/finance/wb/import')
def wb_import_apply(body: WbImportRequest, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ..services import wb_finance_import
    if not body.preview_hash: raise HTTPException(422,'Сначала проверьте файл и контрольные суммы.')
    result=wb_finance_import.apply(db,user,body.manifest,wb_import_file(body),body.filename,body.preview_hash)
    db.commit()
    return result


def wb_import_source(job_id: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    from urllib.parse import quote
    from ..marketplace_work_models import MarketplaceAccount, MarketplaceJob
    from ..attachment_models import Attachment
    job=db.scalar(select(MarketplaceJob).join(MarketplaceAccount,
        (MarketplaceAccount.id==MarketplaceJob.account_id)&(MarketplaceAccount.tenant_id==MarketplaceJob.tenant_id)).where(
        MarketplaceJob.tenant_id==user['tenant_id'],MarketplaceJob.id==job_id,MarketplaceJob.kind=='finance',
        MarketplaceAccount.provider=='wb'))
    imported=(job.result or {}).get('cabinet_import') if job else None
    attachment=db.scalar(select(Attachment).where(Attachment.tenant_id==user['tenant_id'],
        Attachment.object_type=='wb_finance_report',Attachment.object_id==job_id,
        Attachment.id==imported.get('source_file_id'))) if imported else None
    if attachment is None: raise HTTPException(404,'Исходный файл отчёта не найден.')
    return Response(content=attachment.data,media_type=attachment.mime_type,headers={
        'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff',
        'Content-Disposition':"attachment; filename*=UTF-8''"+quote(attachment.file_name,safe='')})


def wb_import_template(user=Depends(require('finance.read'))):
    from ..services.wb_finance_import import REQUIRED
    return Response(content='\ufeff'+';'.join(REQUIRED)+'\n',media_type='text/csv; charset=utf-8',headers={
        'Cache-Control':'private, no-store','Content-Disposition':'attachment; filename="wb-report-columns.csv"'})
