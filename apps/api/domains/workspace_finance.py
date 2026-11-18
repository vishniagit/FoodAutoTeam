"""Financial workspace routes, preserving the established /v2 wire contracts.

Included by workspace_v2.router; legacy ledger, OPEX and payment command routers
keep their existing ownership. This module only isolates the financial workspace.
"""
from ..security import effective_roles

from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, ConfigDict
from ..services.wb_finance_import import Manifest as WbImportManifest
from sqlalchemy import select
from ..models import SKU
from ..security import db_session, require, permissions
from ..services import workspace_v2 as read
from ..services.operations import claim
from ..services.audit import log
from ..services.report_cache import cached
from ..services.payout_register_v2 import Received as PayoutReceived

router = APIRouter()

from ..services.product_economics import ScenarioInput, ScenarioSave


@router.get('/finance/economics')
def offer_economics(month: str, response: Response, user=Depends(require('finance.read')), db=Depends(db_session)):
    from ..services import product_economics
    response.headers['Cache-Control'] = 'no-store'
    result = product_economics.sources(db, user, month)
    # Internal evidence is persisted with scenarios; the table only needs metadata.
    return {**result, 'items': [{k:v for k,v in row.items() if k != 'source'} for row in result['items']]}


@router.post('/finance/economics/compare')
def compare_offer_economics(body: ScenarioInput, response: Response, user=Depends(require('finance.read')), db=Depends(db_session)):
    from ..services import product_economics
    response.headers['Cache-Control'] = 'no-store'
    return product_economics.preview(db, user, body)


@router.get('/finance/economics/scenarios')
def product_scenarios(month: str, response: Response, user=Depends(require('finance.read')), db=Depends(db_session)):
    from ..services import product_economics
    response.headers['Cache-Control'] = 'no-store'
    return product_economics.listing(db, user, month)


@router.get('/finance/economics/scenarios/{revision_id}')
def product_scenario(revision_id: str, response: Response, user=Depends(require('finance.read')), db=Depends(db_session)):
    from ..services import product_economics
    response.headers['Cache-Control'] = 'no-store'
    row = product_economics.revision(db, user, revision_id)
    return {'id': row.id, 'snapshot': row.snapshot}


@router.post('/finance/economics/scenarios', status_code=201)
def save_product_scenario(body: ScenarioSave, response: Response, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ..services import product_economics
    from sqlalchemy.exc import IntegrityError
    try:
        result = product_economics.save(db, user, body)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Сценарий уже изменился. Сверьте актуальную ревизию; введённые значения можно сохранить копией') from None
    response.headers['Cache-Control'] = 'no-store'
    return result


@router.get('/finance/economics/scenarios/{revision_id}/comparison')
def compare_product_scenarios(revision_id: str, baseline_id: str, response: Response,
                             user=Depends(require('finance.read')), db=Depends(db_session)):
    from ..services import product_economics
    response.headers['Cache-Control'] = 'no-store'
    return product_economics.compare_revisions(db, user, revision_id, baseline_id)


@router.get("/products/costs")
def products_costs(user=Depends(require("finance.read")), db=Depends(db_session)):
    """Unit cost of every working product, those that sell and have none first."""
    from ..services import costs_v2

    return costs_v2.listing(db, user)


class CostLine(BaseModel):
    id: str = Field(max_length=64)
    version: int = Field(ge=1)
    cost: Decimal = Field(gt=0, le=10000000, max_digits=18, decimal_places=2)


class CostsInput(BaseModel):
    items: list[CostLine] = Field(min_length=1, max_length=1000)


@router.post("/products/costs")
def products_costs_save(
    body: CostsInput, user=Depends(require("finance.read")), db=Depends(db_session)
):
    from ..services import costs_v2

    result = costs_v2.save(db, user, body.items)
    db.commit()
    return result


@router.get("/finance/overview")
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


@router.get('/finance/structure')
def finance_structure(
    since: date | None = None, until: date | None = None,
    months: int | None = Query(None, ge=1, le=12),
    user=Depends(require('finance.read')), db=Depends(db_session),
    mode: Literal['fact', 'plan'] = 'fact',
):
    from ..services import expense_structure, expense_scenarios
    start, end = expense_scenarios.period(db, user['tenant_id'], since, until)
    if start.year < 2:
        raise HTTPException(422, 'Для сравнения нужен доступный предыдущий период')
    result = expense_structure.report(db, user, start, end, months if mode == 'fact' else None)
    if mode == 'plan':
        scenario = expense_scenarios.listing(db, user, start, end, mode='plan')
        return expense_scenarios.apply_structure(result, scenario)
    result['scenario'] = {'mode': 'fact'}
    return result


@router.get('/finance/unit-economics')
def finance_unit_economics(
    response: Response, since: date | None = None, until: date | None = None,
    mode: Literal['fact', 'plan'] = 'fact', provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all',
    user=Depends(require('finance.read')), db=Depends(db_session),
):
    from ..services import expense_scenarios
    start, end = expense_scenarios.period(db, user['tenant_id'], since, until)
    response.headers['Cache-Control'] = 'no-store'
    return expense_scenarios.listing(db, user, start, end, mode=mode, provider=provider)


from ..services.expense_scenarios import PlanInput as ExpensePlanInput


@router.put('/finance/unit-economics/{sku_id}/{provider}/plan')
def finance_expense_plan(
    sku_id: str, provider: Literal['wb', 'ozon', 'ym'], body: ExpensePlanInput, response: Response,
    user=Depends(require('finance.write')), db=Depends(db_session),
):
    from sqlalchemy.exc import IntegrityError
    from ..services import expense_scenarios
    result = expense_scenarios.save(db, user, sku_id, provider, body)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'План изменился. Обновите данные перед повторным сохранением') from None
    response.headers['Cache-Control'] = 'no-store'
    return result


@router.get('/finance/structure.xlsx', response_class=Response, responses={200:{'content':{
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':{'schema':{'type':'string','format':'binary'}}}}})
def finance_structure_xlsx(
    since: date | None = None, until: date | None = None,
    months: int = Query(6, ge=1, le=12),
    user=Depends(require('finance.read')), db=Depends(db_session),
    mode: Literal['fact', 'plan'] = 'fact',
):
    from ..services.expense_structure_export import workbook
    from ..services.catalog_export import MIME
    report = finance_structure(since, until, months, user, db, mode)
    filename = 'expense-structure-plan.xlsx' if mode == 'plan' else 'expense-structure.xlsx'
    return Response(workbook(report), media_type=MIME,
                    headers={'Content-Disposition':f'attachment; filename="{filename}"','Cache-Control':'no-store'})


class CostEdit(BaseModel):
    version: int = Field(ge=1)
    cost: Decimal = Field(gt=0, le=10000000, max_digits=18, decimal_places=2)


@router.patch("/products/{sku_id}/cost")
def edit_cost(
    sku_id: str,
    body: CostEdit,
    user=Depends(require("finance.read")),
    db=Depends(db_session),
):
    from .catalog import invalidate_approvals

    if "catalog.write" not in permissions(user) and "finance" not in effective_roles(user):
        raise HTTPException(403, "Нет права менять себестоимость")
    sku = db.scalar(
        select(SKU)
        .where(SKU.tenant_id == user["tenant_id"], SKU.id == sku_id)
        .with_for_update()
    )
    if not sku:
        raise HTTPException(404, "Товар не найден")
    if sku.version != body.version:
        raise HTTPException(409, "Карточка изменилась. Обновите данные")
    if sku.cost != body.cost:
        before = sku.cost
        claim(db, sku, body.version)
        sku.cost = body.cost
        from ..services.product_cost_history import record_legacy_edit
        record_legacy_edit(db, user, sku, before)
        invalidate_approvals(db, sku, user)
        log(
            db,
            user,
            "catalog.cost_updated",
            {"id": sku.id, "before": str(before), "after": str(body.cost)},
        )
    db.commit()
    return {"id": sku.id, "version": sku.version, "cost": str(sku.cost)}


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


@router.get("/finance/ozon-fees")
def finance_ozon_fees(user=Depends(require("finance.read")), db=Depends(db_session)):
    from ..services import ozon_fees_v2

    return cached(db, user, "ozon-fees", lambda: ozon_fees_v2.report(db, user))


@router.get("/finance/wb-fees")
def finance_wb_fees(user=Depends(require("finance.read")), db=Depends(db_session)):
    from ..services import ozon_fees_v2

    return cached(db, user, "wb-fees", lambda: ozon_fees_v2.report(db, user, "wb"))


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


@router.get('/finance/wb/export')
def finance_wb_export(
    filters=Depends(wb_filters), kind: Literal['products', 'reports', 'operations'] = 'products',
    q: str = Query('', max_length=200),
    category: str = Query('', pattern=r'^(commission|acquiring|logistics|storage|acceptance|penalties|ads|loyalty|other|compensation)?$'),
    user=Depends(require('finance.read')), db=Depends(db_session),
):
    from ..services import wb_finance_v2
    content = wb_finance_v2.csv_export(db, user, kind=kind, q=q, category=category, **filters)
    return Response(content, media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="wb-finance-{kind}.csv"'})


@router.get("/finance/payouts/register")
def finance_payout_register(
    user=Depends(require("finance.read")), db=Depends(db_session)
):
    """Closed payout periods with what arrived in the bank and how it was reconciled."""
    from ..services import payout_register_v2

    return payout_register_v2.listing(db, user)


@router.post("/finance/payouts/{provider}/{since}/received")
def finance_payout_received(
    provider: str,
    since: str,
    body: "PayoutReceived",
    user=Depends(require("finance.read")),
    db=Depends(db_session),
):
    """Money for a period arrived: registered and reconciled, a difference accepted or sent to a task."""
    from ..services import payout_register_v2

    result = payout_register_v2.receive(db, user, provider, since, body)
    db.commit()
    return result


@router.get("/finance/payouts")
def finance_payouts(user=Depends(require("finance.read")), db=Depends(db_session)):
    from ..services import payouts_v2

    return payouts_v2.overview(db, user)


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


@router.get('/finance/wb/import/source/{job_id}')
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


@router.get('/finance/wb/import/template')
def wb_import_template(user=Depends(require('finance.read'))):
    from ..services.wb_finance_import import REQUIRED
    return Response(content='\ufeff'+';'.join(REQUIRED)+'\n',media_type='text/csv; charset=utf-8',headers={
        'Cache-Control':'private, no-store','Content-Disposition':'attachment; filename="wb-report-columns.csv"'})
