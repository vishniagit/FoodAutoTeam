"""NAV1 counters use the signed-in actor, local facts and existing queues."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256

from sqlalchemy.orm import Session

from apps.api.expense_models import ExpenseRequest
from apps.api.finance_source_models import FinancialLinkedSource, FinancialSourceRun
from apps.api.marketplace_work_models import MarketplaceFact, MarketplaceOffer
from apps.api.models import Approval, Task, TaskApproval
from apps.api.mp_action_models import MPAction
from apps.api.opex_models import CashPayrollGrant, OpexEntry
from apps.api.pnl_models import PnlMonth
from apps.api.security import actor
from apps.api.services import approval_gates, approval_objects, platform_myday_inputs
from apps.api.supplier_sku_models import SKUProcurementParameter
from apps.api.warehouse_stock_models import FulfillmentDecision, WarehouseStockRow, WarehouseStockSnapshot
from apps.api.workspace_models import PurchaseOrder, Supplier
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401


PATH = '/v3/myday/inputs'
NOVEMBER = date(2026, 11, 1)


def counters(client):
    response = client.get(PATH)
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    assert all(item['href'].startswith('/') for item in response.json()['items'])
    return {item['key']: item['count'] for item in response.json()['items']}


def test_empty_and_requires_sign_in(client):
    assert counters(client) == {}
    client.app.dependency_overrides.pop(actor)
    assert client.get(PATH).status_code == 401


def test_openapi_contract(client):
    contract = client.app.openapi()
    response = contract['paths'][PATH]['get']['responses']['200']
    assert response['content']['application/json']['schema'] == {'$ref': '#/components/schemas/MyDayInputs'}


def test_actionable_counts_and_actor_scope(client, engine, populated, monkeypatch):
    stamp = datetime(2026, 12, 4, tzinfo=timezone.utc)
    monkeypatch.setattr(platform_myday_inputs, 'now', lambda: stamp)
    with Session(engine) as db:
        db.get(Task, 'task').due_at = stamp - timedelta(days=2)
        db.add(Task(id='someone-elses-task', tenant_id='pa1', role='marketplace_manager',
                    source='manual', title='Чужая задача', due_at=stamp - timedelta(days=1)))
        for task_id, target in [('mine', 'person'), ('someone-else', 'other-person')]:
            db.add(Task(id=task_id, tenant_id='pa1', role='marketplace_manager',
                        source='manual', title=task_id, status='waiting', approval_state='in_review'))
            db.add(TaskApproval(tenant_id='pa1', task_id=task_id, round_no=1, step_order=1, status='pending',
                                approver_user_id=target, label='Согласовать', requested_by='requester',
                                requested_role='head'))
        for tenant in ('pa1', 'other'):
            db.add(OpexEntry(tenant_id=tenant, day=NOVEMBER, amount=100, category='Без статьи',
                             kind='unclassified', review=True, created_by='finance'))
        db.add(OpexEntry(tenant_id='pa1', day=NOVEMBER, amount=100, category='Банковская строка',
                         kind='unclassified', source_key='bank', review=True, created_by='finance'))
        db.add(PnlMonth(tenant_id='pa1', month=NOVEMBER, status='draft'))
        db.add(Supplier(id='supplier', tenant_id='pa1', name='Поставщик', country='Россия', language='ru', lead_days=20, moq=100, pack_size=5))
        db.add(SKUProcurementParameter(tenant_id='pa1', sku_id='sku', supplier_id='supplier', production_days=0,
                                      delivery_days=14, moq=100, pack_units=5, source_ref='Договор', effective_on=NOVEMBER))
        db.add(PurchaseOrder(tenant_id='pa1', supplier_id='supplier', sku_id='sku', quantity=100,
                             unit_cost=20, expected_on=NOVEMBER))
        db.add(WarehouseStockSnapshot(id='stock', tenant_id='pa1', as_of=NOVEMBER, source='integration',
                                      payload_hash='1'*64, row_count=2, total=3, author='fixture'))
        for warehouse in ('А', 'Б'):
            db.add(WarehouseStockRow(tenant_id='pa1', snapshot_id='stock', warehouse=warehouse,
                                     code='new-code', quantity=1))
        db.add(FulfillmentDecision(tenant_id='pa1', kind='article', code='new-code', name='Артикул',
                                   confidence='low', status='pending', source='fixture', proposal={}))
        db.add(MarketplaceOffer(tenant_id='pa1', account_id='wb', external_sku='unlinked'))
        db.add(MarketplaceOffer(tenant_id='other', account_id='wb', external_sku='foreign'))
        db.add(MarketplaceFact(tenant_id='pa1', account_id='wb', kind='questions', source_id='question',
                               external_sku='1', day=NOVEMBER, category='new', raw={}, payload_hash='h', job_id='fixture'))
        db.add(MarketplaceFact(tenant_id='pa1', account_id='wb', kind='reviews', source_id='r',
                               external_sku='1', day=NOVEMBER, category='review', raw={}, payload_hash='h', job_id='fixture'))
        db.add(MPAction(tenant_id='pa1', provider='wb', kind='ads_minus', subject='1', payload={},
                        preview={}, created_by='another-user', status='draft'))
        request = ExpenseRequest(id='expense', tenant_id='pa1', title='Заявка на расход', counterparty='Поставщик',
                                 amount=Decimal('500.00'), pnl_code='company_opex', allocations=[], payment_schedule=[],
                                 source_note='', documents=[], status='submitted', approval_id='approval', created_by='other-person')
        db.add(request)
        db.flush()
        approval = Approval(id='approval', tenant_id='pa1', title=request.title, requester='other-person',
                            requester_roles=['finance'], template_id='template', route=['head'], object_type='expense_request',
                            object_id=request.id, object_version=request.terms_version,
                            snapshot=approval_objects.snapshot('expense_request', request))
        db.add(approval)
        approval_gates.bind_approval(db, approval, approval_gates.requirements(db, 'pa1', 'expense_request', request))
        db.commit()

    assert counters(client) == {
        'overdue_tasks': 1, 'task_approvals': 1, 'expense_review': 1,
        'missing_costs': 1, 'month_close': 1, 'expense_approvals': 1, 'order_approvals': 1,
        'procurement_parameters': 1, 'fulfillment_articles': 1,
        'unanswered_feedback': 2, 'autopilot_queue': 2, 'unlinked_cards': 1,
    }
    # Even on a warm cache, a changed payroll grant changes the result immediately.
    with Session(engine) as db:
        db.add(CashPayrollGrant(tenant_id='pa1', subject_hash=sha256(b'person').hexdigest(), source_ref='fixture'))
        db.commit()
    assert counters(client)['expense_review'] == 2

    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    assert counters(client) == {
        'overdue_tasks': 1, 'task_approvals': 1, 'unanswered_feedback': 2, 'autopilot_queue': 1,
    }
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager', identity='other-person')
    assert counters(client) == {'task_approvals': 1, 'unanswered_feedback': 2, 'autopilot_queue': 1}
    client.app.dependency_overrides[actor] = lambda: user('designer')
    assert counters(client) == {}


def test_private_source_lines_are_counted_only_with_a_grant(client, engine):
    with Session(engine) as db:
        db.add(FinancialLinkedSource(id='tonya', tenant_id='pa1', document_id='fixture-spreadsheet',
                                    url='https://invalid.example/', name='ТОНЯ ПП', owner_subject='person',
                                    owner_roles=['head'], configuration={'private': True}, latest_run_id='run'))
        db.add(FinancialSourceRun(id='run', tenant_id='pa1', source_id='tonya', job_id='fixture',
                                  source_version=1, raw_hash='a'*64, content_hash='b'*64,
                                  preview_hash='c'*64, snapshot={}, summary={'invalid': 1, 'conflicts': 1, 'unchanged': 1}))
        db.commit()
    assert counters(client) == {}
    with Session(engine) as db:
        db.add(CashPayrollGrant(tenant_id='pa1', subject_hash=sha256(b'person').hexdigest(), source_ref='fixture'))
        db.commit()
    assert counters(client) == {'source_review': 2}
    client.app.dependency_overrides[actor] = lambda: user(identity='someone-else')
    assert counters(client) == {}
