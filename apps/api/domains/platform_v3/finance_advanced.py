"""P21: explicit aliases of core commands retain their ACL, CAS and audit.

Only the allowlisted operations are exposed. No collectors or cost-version
writes are mounted here; supplier plans remain internal records of bank facts.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, RootModel
from typing import Any, Literal
from uuid import UUID

from ...security import actor, db_session, require
from ...domains import workspace_finance, expense_requests, order_payments, lot_costs, lot_allocations, calculation_center, pnl, payout_reconciliation, approvals
from ...services import platform_finance_advanced as view
from ...services.platform_ops_cache import cached
from ...services.audit import log
from .ops_common import private_response


class FinanceObject(RootModel[dict[str, Any]]):
    pass


class FinanceList(RootModel[list[dict[str, Any]]]):
    pass


router = APIRouter(prefix='/finance/advanced', tags=['platform-finance-advanced'], dependencies=[Depends(private_response)])


def mount(source, mapping, *, lists=()):
    """Reuse endpoint functions and dependencies, never duplicate core commands."""
    for route in source.routes:
        if not isinstance(route, APIRoute) or route.path not in mapping:
            continue
        router.add_api_route(mapping[route.path], route.endpoint, methods=sorted(route.methods),
                             status_code=route.status_code, dependencies=route.dependencies,
                             response_model=FinanceList if route.path in lists and route.methods == {'GET'} else FinanceObject,
                             openapi_extra={'requestBody': {'required': True, 'content': {
                                 'application/octet-stream': {'schema': {'type': 'string', 'format': 'binary'}}}}}
                             if route.path == '/calculation-center/read-file' else None,
                             name='p21_' + route.name)


mount(workspace_finance.router, {
    '/finance/wb': '/wb', '/finance/wb/operations': '/wb/operations',
    '/finance/payouts/register': '/payouts',
    '/finance/supplier-payments': '/supplier-payments',
    '/finance/wb/import/preview': '/wb/import/preview',
    '/finance/wb/import': '/wb/import',
})
mount(expense_requests.router, {route.path: route.path.replace('/v2/finance/expense-requests', '/requests')
                              for route in expense_requests.router.routes})
mount(order_payments.router, {route.path: route.path.replace('/order-payments', '/order-payments')
                             for route in order_payments.router.routes if route.methods == {'GET'}})
mount(lot_costs.router, {route.path: route.path for route in lot_costs.router.routes},
      lists=('/lot-costs', '/lot-costs/options', '/lot-costs/{identity}/history'))
mount(lot_allocations.router, {route.path: route.path for route in lot_allocations.router.routes})
mount(payout_reconciliation.router, {
    '/payout-reconciliation/records': '/payout-events',
    '/payout-reconciliation/records/{identity}': '/payout-events/{identity}',
})
mount(calculation_center.router, {
    '/calculation-center': '/calculations',
    '/calculation-center/read-file': '/calculations/read-file',
    '/calculation-center/imports': '/calculations/imports',
    '/calculation-center/imports/preview': '/calculations/imports/preview',
    '/calculation-center/rows': '/calculations/rows',
    '/calculation-center/rows/{identity}': '/calculations/rows/{identity}',
    '/calculation-center/rows/{identity}/resolve': '/calculations/rows/{identity}/resolve',
    '/calculation-center/rows/{identity}/comparison': '/calculations/rows/{identity}/comparison',
    '/calculation-center/products/{sku_id}/costs': '/calculations/products/{sku_id}/costs',
    '/calculation-center/products/{sku_id}/preview': '/calculations/products/{sku_id}/preview',
    '/calculation-center/products/{sku_id}/records': '/calculations/products/{sku_id}/records',
    '/calculation-center/products/{sku_id}/facts': '/calculations/products/{sku_id}/facts',
    '/calculation-center/budget/preview': '/calculations/budget/preview',
    '/calculation-center/budget/records': '/calculations/budget/records',
    '/calculation-center/records/{identity}/order': '/calculations/records/{identity}/order',
})
# P14 owns cost versions. The above history alias is GET-only.
router.routes[:] = [route for route in router.routes if not (
    route.path.endswith('/calculations/products/{sku_id}/costs') and 'POST' in route.methods)]
mount(pnl.router, {
    '/pnl/{month}': '/budget/{month}',
    '/pnl/{month}/budget': '/budget/{month}/plan',
    '/pnl/{month}/budget/approve': '/budget/{month}/approve',
    '/pnl/{month}/changes': '/budget/{month}/history',
    '/pnl/{month}/import-preview': '/budget/{month}/import-preview',
})
# Keep the monthly report read-only; P6 owns manual actuals and closing.
router.routes[:] = [route for route in router.routes if not (
    route.path.endswith('/budget/{month}') and 'PUT' in route.methods)]


@router.get('/requests/{identity}/approval', response_model=FinanceObject)
def request_approval(identity: str, user=Depends(require('approvals.read')), db=Depends(db_session)):
    row = expense_requests.service.owned(db, user, identity)
    approval = expense_requests.service.approval(db, row)
    if approval is None:
        raise HTTPException(404, 'Заявка ещё не отправлена на согласование')
    if not approvals.is_visible(approval, user, db):
        raise HTTPException(404, 'Согласование не найдено')
    return approvals.approval_dict(approval, user, db)


@router.post('/requests/{identity}/decision', response_model=FinanceObject)
def decision(identity: str, body: approvals.DecisionInput, user=Depends(require('approvals.decide')), db=Depends(db_session)):
    row = expense_requests.service.owned(db, user, identity)
    from ...services.pnl_period_lock import assert_request_open
    assert_request_open(db,user['tenant_id'],row.allocations)
    if not row.approval_id:
        raise HTTPException(409, 'Сначала отправьте заявку на согласование')
    return approvals.decide(row.approval_id, body, user, db)


@router.post('/requests/for-order/{order_id}', status_code=201, response_model=FinanceObject)
def request_for_order(order_id: str, body: expense_requests.Create,
                      user=Depends(require('finance.write')), db=Depends(db_session)):
    # Keep the link in the core's document references; the core request hash,
    # approval snapshot and audit all include it in the same transaction.
    order_payments.service.order(db, user, order_id)
    reference = 'purchase_order:' + order_id
    values = list(body.documents)
    if reference not in values:
        values.append(reference)
    linked = expense_requests.Create.model_validate({**body.model_dump(), 'documents': values})
    return expense_requests.create(linked, user, db)


@router.post('/payouts/{provider}/{since}/received', response_model=FinanceObject)
def receive_payout(provider: str, since: str, body: workspace_finance.PayoutReceived,
                   user=Depends(require('finance.write')), db=Depends(db_session)):
    def operation():
        from ...services import payout_register_v2
        result = payout_register_v2.receive(db, user, provider, since, body)
        log(db, user, 'finance.payout_reconciled', {'provider': provider, 'since': since,
            'received_on': body.received_on.isoformat(), 'amount': str(body.amount),
            'document': body.document, 'state': result['state'], 'allocated': result['allocated']})
        return result
    return expense_requests.commit(db, operation)


def save_order_payment(db, user, order_id, body, action):
    def operation():
        result = order_payments.service.save(db, user, order_id, body, action)
        if not result.get('unchanged'):
            log(db, user, 'finance.order_payment_' + action,
                {'order_id': order_id, 'order_version': body.order_version,
                 'plan_version': body.version, 'idempotency_key': body.idempotency_key})
        return result
    return expense_requests.commit(db, operation)


@router.put('/order-payments/orders/{order_id}/terms', response_model=FinanceObject)
def order_terms(order_id: str, body: order_payments.service.TermsInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    return save_order_payment(db, user, order_id, body, 'terms')


@router.post('/order-payments/orders/{order_id}/confirm', response_model=FinanceObject)
def order_confirm(order_id: str, body: order_payments.service.ActionInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    return save_order_payment(db, user, order_id, body, 'confirm')


@router.post('/order-payments/orders/{order_id}/cancel', response_model=FinanceObject)
def order_cancel(order_id: str, body: order_payments.service.ActionInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    return save_order_payment(db, user, order_id, body, 'cancel')


@router.post('/order-payments/orders/{order_id}/payments', response_model=FinanceObject)
def order_payment(order_id: str, body: order_payments.service.PaymentInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    return save_order_payment(db, user, order_id, body, 'payment')


@router.get('/plan-fact/{month}', response_model=FinanceObject)
def plan_fact(month: str, mode: Literal['month', 'quarter', 'ytd'] = 'month', user=Depends(require('finance.read')), db=Depends(db_session)):
    from ...services.platform_finance_cache import finance_cached
    return finance_cached(db,user,'f2-plan-fact',lambda: view.plan_fact(db,user,month) if mode=='month' else view.plan_fact_period(db,user,month,mode),month,mode)


@router.get('/supplier-aging', response_model=FinanceObject)
def supplier_aging(user=Depends(require('finance.read')), db=Depends(db_session)):
    return view.supplier_aging(db,user)


class ApplyLotCost(BaseModel):
    version: int = Field(ge=1,strict=True)
    expected_version: int = Field(ge=0,strict=True)
    request_key: UUID


@router.post('/lot-costs/{identity}/apply', response_model=FinanceObject)
def apply_lot_cost(identity: str, body: ApplyLotCost, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ...cost_models import LotCost
    from ...calculation_schemas import CalculationCostInput
    from ...services.operations import owned
    from ...services.lot_costs import basis_current, calculate
    from ...services.calculation_center import save_cost
    def operation():
        row=owned(db,LotCost,identity,user['tenant_id'])
        if row.version!=body.version or row.status!='finalized' or not basis_current(db,user['tenant_id'],row):
            raise HTTPException(409,'Зафиксируйте актуальный расчёт партии перед применением')
        calculation=calculate(row.basis,row.charges)
        if calculation!=row.calculation:
            raise HTTPException(409,'Пересоздайте расчёт партии по годным единицам')
        return save_cost(db,user,row.basis['sku_id'],CalculationCostInput(
            expected_version=body.expected_version,effective_on=row.effective_on,state='confirmed',unit='ед.',
            source_ref='Партия '+row.basis['lot'],request_key=body.request_key,
            lines=[{'kind':'product','label':'Полная стоимость годной единицы партии','quantity':'1',
                    'unit_price':calculation['unit_cost'],'unit':'ед.','source_ref':'lot-cost:'+row.id}]),
            bulk_evidence={'lot_cost_id':row.id,'lot_cost_version':row.version,'lot_basis':row.basis})
    return expense_requests.commit(db,operation)


@router.get('/wb/import/template', response_class=Response, responses={200: {'content': {
    'text/csv': {'schema': {'type': 'string', 'format': 'binary'}}}}})
def wb_template(user=Depends(require('finance.read'))):
    return workspace_finance.wb_import_template(user)


@router.get('/wb/import/source/{job_id}', response_class=Response, responses={200: {'content': {
    'application/octet-stream': {'schema': {'type': 'string', 'format': 'binary'}}}}})
def wb_source(job_id: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    return workspace_finance.wb_import_source(job_id, user, db)


@router.get('/fees', response_model=FinanceObject)
def fees(month: str, provider: Literal['wb', 'ozon'] = 'wb', q: str = Query('', max_length=200),
         category: str = Query('', max_length=60), user=Depends(require('finance.read')), db=Depends(db_session)):
    result = cached(db, user, 'p21-fees', lambda: view.fees(db, user, month, provider), month, provider,
                    audit_prefixes=('finance.', 'pnl.', 'cash.', 'cash_ledger.', 'opex.', 'expense.', 'expense_request.',
                                    'marketplace.', 'wb_finance.', 'catalog.', 'product_cost.', 'calculation.',
                                    'lot_cost.', 'lot_allocation.', 'order_payment.'))
    return view.filter_fees(result, q, category)


class AdvancedFinanceExport(BaseModel):
    month: str = Field(pattern=r'^(20\d{2}|2100)-(0[1-9]|1[0-2])$')
    provider: Literal['wb', 'ozon'] = 'wb'
    kind: Literal['fees', 'products', 'reports', 'operations'] = 'fees'
    q: str = Field(default='', max_length=200)
    category: str = Field(default='', max_length=60)
    report: str | None = Field(default=None, max_length=180)
    account_id: str | None = Field(default=None, max_length=64)


@router.post('/export', response_class=Response, responses={200: {'content': {
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': {'schema': {'type': 'string', 'format': 'binary'}}}}})
def export(body: AdvancedFinanceExport, user=Depends(require('finance.read')), db=Depends(db_session)):
<<<<<<< HEAD
    return view.workbook(db, user, body).response()
||||||| 241cff4
    return Response(view.workbook(db, user, body), media_type=view.MIME,
                    headers={'Content-Disposition': 'attachment; filename="finance.xlsx"'})
=======
    return Response(view.workbook(db, user, body), media_type=view.MIME,
                    headers={'Content-Disposition': 'attachment; filename="finance.xlsx"'})


from ...services.payout_register_v2 import Match


@router.post('/payouts/{provider}/{since}/match', response_model=FinanceObject)
def match_payout(provider: str, since: str, body: Match, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ...services.payout_register_v2 import match
    return expense_requests.commit(db,lambda: match(db,user,provider,since,body))
>>>>>>> platform/F2
