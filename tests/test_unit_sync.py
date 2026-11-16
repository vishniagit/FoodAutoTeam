"""U1 acceptance: synthetic workbook, disposable DB, no external API requests."""
from copy import deepcopy
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
from types import SimpleNamespace
from uuid import uuid4
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func, text
from sqlalchemy.orm import Session
from apps.api.main import app as registered_app
from apps.api.models import Base, SKU, Audit, Task
from apps.api.opex_models import CashPayrollGrant, OpexEntry
from apps.api.unit_sync_models import UnitArticleLink as Link, FFNorm
from apps.api.calculation_models import ProductCostVersion as Cost, CalculationRecord as Record
from apps.api.finance_source_models import FinancialLinkedSource as Source, FinancialSourceRun as Run, FinancialSourceApplication as Application
from apps.api.security import actor
from apps.api.services import unit_sync as unit, unit_workbook as reader, finance_sources as sources, finance_sources_jobs as jobs
from apps.api.services.finance_source_access import SERVICE_ID, worker_scope
from apps.api.services.finance_sources_download import download, SourceDownloadError
from apps.api.domains.platform_v3.unit_sync import router
from apps.api.domains.platform_v3.finance_input import router as finance_input_router
from scripts.finance_source_connect import connect

FIXTURE = Path(__file__).parent/'fixtures/unit_economics_v1.xlsx'
OWNER = {'id': 'unit-owner', 'tenant_id': 'one', 'roles': ['head'], 'demo': False}


def test_unit_routes_and_reused_apply_have_one_runtime_handler():
    from collections import Counter
    from fastapi.routing import iter_route_contexts
    expected = {('/v3'+route.path, method) for route in router.routes for method in route.methods}
    expected.add(('/v3/finance/source-runs/{identity}/apply', 'POST'))
    actual = Counter((route.path, method) for route in iter_route_contexts(registered_app.routes)
                     for method in route.methods if (route.path, method) in expected)
    assert actual == {key: 1 for key in expected}


@pytest.fixture
def stand(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'u1.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for sid, code in [('alpha', '111'), ('beta', '222')]:
            db.add(SKU(id=sid, tenant_id='one', code=code, name='Тестовый продукт '+sid, category='', stock=0, cost=0, price=0))
        db.add(CashPayrollGrant(tenant_id='one', subject_hash=sha256(OWNER['id'].encode()).hexdigest(), source_ref='Synthetic explicit financial grant'))
        db.commit()
        args = SimpleNamespace(tenant='one', profile=reader.PROFILE, drive_id='synthetic12345', name='Тест ЮНИТ', hour=3, minute=None, legacy_import=None, apply=True)
        source = connect(db, args); identity = source.id
    user = deepcopy(OWNER)
    app = FastAPI(); app.state.engine = engine; app.include_router(router, prefix='/v3'); app.include_router(finance_input_router, prefix='/v3'); app.dependency_overrides[actor] = lambda: user
    with TestClient(app) as client: yield client, engine, user, identity
    engine.dispose()


def capture(engine, identity, fixture=FIXTURE):
    with Session(engine) as db:
        source = sources.owned(db, 'one', identity, lock=True); sources.enqueue(db, source); db.commit()
    lease = jobs.claim_job(engine, source_id=identity, tenant='one')
    def fetch(document, target):
        assert document == 'synthetic12345'
        copyfile(fixture, target)
        return {'raw_hash': sha256(target.read_bytes()).hexdigest()}
    result = jobs.process_one(engine, lease, fetch=fetch)
    assert result['state'] == 'succeeded', result
    return result['run_id']


def accept(client, run, *, activate=True):
    result = client.get('/v3/finance/source-runs/'+run)
    assert result.status_code == 200, result.text
    preview = result.json()
    body = {'source_version': preview['source_version'], 'preview_hash': preview['preview_hash'], 'activate': activate,
            'selected_rows': [r['id'] for r in preview['rows'] if r['selected_default']], 'request_key': str(uuid4())}
    return client.post('/v3/finance/source-runs/'+run+'/apply', json=body), body


def count(db, model): return db.scalar(select(func.count()).select_from(model))


def test_reader_uses_cost_columns_not_quantities_and_keeps_formula_errors_missing():
    parsed = reader.read(FIXTURE)
    assert parsed['year'] == 2026 and parsed['month'] == '2026-10'
    cost = next(r for r in parsed['rows'] if r['kind'] == 'cost' and r['article'] == 'изделие альфа')
    assert cost['valid'] and cost['values']['onec_cost'] == '180.000000' and cost['values']['unit_cost'] == '200.000000'
    bad = next(r for r in parsed['rows'] if r['kind'] == 'cost' and r['article'] == 'изделие бета')
    assert not bad['valid'] and bad['values']['unit_cost'] is None and bad['issues']
    unknown = next(r for r in parsed['rows'] if r['kind'] == 'cost' and r['article'] == 'несвязанный')
    assert unknown['values']['packaging'] == '0.000000' and unknown['values']['packaging_from_total']
    assert all(r['catalog_code'] for r in parsed['rows'] if r['kind'] == 'scenario')


def test_initial_accept_automatic_diff_and_no_duplicate_targets(stand, tmp_path):
    client, engine, user, source = stand
    run = capture(engine, source)
    with Session(engine) as db:
        assert count(db, Cost) == count(db, FFNorm) == count(db, Record) == count(db, OpexEntry) == 0
        assert count(db, Link) >= 4
        assert db.scalar(select(Link).where(Link.internal_key == 'изделие альфа')).status == 'confirmed_claude'
        assert db.scalar(select(Link).where(Link.internal_key == 'несвязанный')).status == 'pending'
    response, body = accept(client, run)
    assert response.status_code == 200, response.text
    assert response.json()['cost'] == 1 and response.json()['ff'] == 1 and response.json()['scenario'] == 3
    assert client.post('/v3/finance/source-runs/'+run+'/apply', json=body).json() == response.json()
    body['activate'] = False
    assert client.post('/v3/finance/source-runs/'+run+'/apply', json=body).status_code == 409
    again = capture(engine, source)
    with Session(engine) as db:
        assert count(db, Cost) == 1 and count(db, FFNorm) == 1 and count(db, Record) == 3 and count(db, OpexEntry) == 0
        assert count(db, Run) == 2
        cost = db.scalar(select(Cost)); assert cost.unit_cost == 200 and cost.effective_on == date(2026, 10, 1)
        assert cost.snapshot['basis']['values']['packaging'] == '20.000000'
        assert db.scalar(select(Task).where(Task.source == 'unit_workbook_review'))
    # Same identity, changed values: automatic append-only revision, once.
    from openpyxl import load_workbook
    changed = tmp_path/'changed.xlsx'; book = load_workbook(FIXTURE)
    book['Себес']['I5'] = 190; book['Себес']['K5'] = 210; book['ФФ']['C2'] = 41; book.save(changed); book.close()
    capture(engine, source, changed); capture(engine, source, changed)
    with Session(engine) as db:
        assert count(db, Cost) == 2 and count(db, FFNorm) == 2 and count(db, Record) == 3
        assert count(db, OpexEntry) == 0
    # A previously fetched run can be inspected but not newly applied.
    old = client.get('/v3/finance/source-runs/'+again).json()
    assert old['stale'] and not old['can_apply']


def test_routes_enforce_financial_grant_scope_cas_and_history(stand):
    client, engine, user, source = stand
    run = capture(engine, source)
    links = client.get('/v3/finance/unit-links').json()['items']
    pending = next(r for r in links if r['status'] == 'pending')
    body = {'version': pending['version'], 'action': 'confirm', 'sku_id': 'alpha', 'factor': '2'}
    assert client.patch('/v3/finance/unit-links/'+pending['id'], json=body).status_code == 200
    assert client.patch('/v3/finance/unit-links/'+pending['id'], json=body).status_code == 409
    history = client.get('/v3/finance/unit-links/'+pending['id']+'/history')
    assert history.status_code == 200 and len(history.json()['items']) == 2
    user['tenant_id'] = 'elsewhere'
    assert client.get('/v3/finance/source-runs/'+run).status_code == 404
    assert client.patch('/v3/finance/unit-links/'+pending['id'], json=body).status_code == 403  # no private grant
    user.update(tenant_id='one', roles=['designer'])
    assert client.get('/v3/finance/unit-links').status_code == 403
    assert client.post('/v3/finance/linked-sources/'+source+'/sync', json={'version': 1}).status_code == 403
    assert client.get('/v3/settings/synchronizations').json() == {'items': []}
    user.update(roles=['finance'], id='no-grant')
    assert client.get('/v3/finance/source-runs/'+run).status_code == 403
    assert client.get('/v3/finance/unit-links').status_code == 403


def test_empty_registry_and_sync_request_only_queues(stand):
    client, engine, user, source = stand
    assert client.get('/v3/finance/unit-links').json()['items'] == []
    listed = client.get('/v3/settings/synchronizations').json()['items']
    assert listed[0]['schedule'] == {'hour': 3, 'minute': 40, 'timezone': 'Europe/Moscow'}
    assert client.get('/v3/finance/linked-sources/'+source+'/runs').json()['items'] == []
    assert client.post('/v3/finance/linked-sources/'+source+'/sync', json={'version': 2}).status_code == 409
    queued = client.post('/v3/finance/linked-sources/'+source+'/sync', json={'version': 1})
    assert queued.status_code == 202 and queued.json()['state'] == 'queued'
    with Session(engine) as db: assert count(db, Run) == count(db, Cost) == 0


def test_unchecked_initial_rows_never_become_automatic_but_can_be_reviewed(stand):
    client, engine, user, source = stand
    run = capture(engine, source)
    preview = client.get('/v3/finance/source-runs/'+run).json()
    body = {'source_version': 1, 'preview_hash': preview['preview_hash'], 'selected_rows': [], 'activate': True, 'request_key': str(uuid4())}
    assert client.post('/v3/finance/source-runs/'+run+'/apply', json=body).status_code == 200
    newer = capture(engine, source)
    with Session(engine) as db: assert count(db, Cost) == count(db, FFNorm) == count(db, Record) == 0
    preview = client.get('/v3/finance/source-runs/'+newer).json()
    row = next(r for r in preview['rows'] if r['kind'] == 'cost' and r['article'] == 'изделие альфа')
    assert row['reason'] == 'initial_review_required' and row['can_apply'] and not row['selected_default']
    body.update(preview_hash=preview['preview_hash'], selected_rows=[row['id']], request_key=str(uuid4()))
    assert client.post('/v3/finance/source-runs/'+newer+'/apply', json=body).status_code == 200
    capture(engine, source)
    with Session(engine) as db:
        assert count(db, Cost) == 1 and count(db, FFNorm) == count(db, Record) == 0


def test_download_drive_confirmation_and_failures_are_bounded(tmp_path):
    document = 'synthetic12345'; calls = []
    def server(request):
        calls.append(request.url)
        if len(calls) == 1:
            return httpx.Response(200, headers={'Content-Type': 'text/html'}, text=f'<form id="download-form" action="https://drive.usercontent.google.com/download" method="get"><input type="hidden" name="id" value="{document}"><input type="hidden" name="confirm" value="t"></form>')
        return httpx.Response(200, content=FIXTURE.read_bytes())
    target = tmp_path/'drive.xlsx'
    download(document, target, provider='google_drive_xlsx', transport=httpx.MockTransport(server))
    assert reader.read(target)['month'] == '2026-10' and len(calls) == 2
    for location in ('http://127.0.0.1/private', 'https://evil.test/private'):
        with pytest.raises(SourceDownloadError, match='unsafe_redirect'):
            download(document, target, provider='google_drive_xlsx', transport=httpx.MockTransport(lambda _: httpx.Response(302, headers={'Location': location})))
    with pytest.raises(SourceDownloadError, match='source_access_required'):
        download(document, target, provider='google_drive_xlsx', transport=httpx.MockTransport(lambda _: httpx.Response(200, headers={'Content-Type': 'text/html'}, text='Login')))
    target.write_bytes(b'invalid')
    with pytest.raises(SourceDownloadError, match='invalid_workbook'): reader.read(target)


def test_month_schedule_is_moscow():
    assert sources.next_run({'schedule': {'hour': 3, 'minute': 40}}, datetime(2026, 11, 15, 0, 41, tzinfo=timezone.utc)) == datetime(2026, 11, 16, 0, 40, tzinfo=timezone.utc)


def test_shifted_headers_are_rejected_and_explicit_year_wins(tmp_path):
    from openpyxl import load_workbook
    path = tmp_path/'shifted.xlsx'
    book = load_workbook(FIXTURE); book['юнит прогноз вбозон']['Y1'] = 'Неизвестный столбец'; book.save(path); book.close()
    with pytest.raises(SourceDownloadError, match='invalid_workbook'): reader.read(path)
    book = load_workbook(FIXTURE); book['Факт окт'].title = 'Факт окт 2025'; book.save(path); book.close()
    assert reader.read(path)['month'] == '2025-10'


def test_plan_delta_scales_catalog_plan_and_keeps_actual_offer_units(stand):
    from apps.api.services.unit_sync_view import enrich
    client, engine, user, source = stand
    run = capture(engine, source); assert accept(client, run)[0].status_code == 200
    with Session(engine) as db:
        result = enrich(db, user, '2026-10', {'items': [{'sku_id': 'alpha', 'provider': 'wb', 'factor': '2',
            'actual': {'units': '10', 'profit': '3000', 'complete': True}, 'source': {'finance': {'expense_groups': {}}}}]})
        row = result['items'][0]
        assert row['file_plan']['price'] == '2000.00'
        assert row['file_plan']['profit'] == '790.00'
        assert row['actual_profit_before_ff_per_unit'] == '300.00'
        assert row['actual_profit_per_unit'] == '210.00' and row['actual_minus_plan'] == '-580.00'
        assert row['fulfillment']['per_unit'] == '90.00' and row['fulfillment']['basis'] == 'ff_norms'
        row['actual']['expense_groups'] = {'fulfillment': '200'}
        row['source']['finance']['expense_groups']['fulfillment'] = '9999'
        enriched = enrich(db, user, '2026-10', {'items': [row]})['items'][0]
        assert enriched['fulfillment']['per_unit'] == '20.00' and enriched['fulfillment']['basis'] == 'system_actual'
        assert enriched['actual_profit_per_unit'] == '300.00' and enriched['actual_minus_plan'] == '-490.00'
        previous = db.scalar(select(FFNorm).where(FFNorm.sku_id == 'alpha'))
        db.add(FFNorm(tenant_id='one', sku_id='alpha', month=date(2026,10,1), normative=40, actual=Decimal('45.000001'),
            source_id=source, run_id=run, identity_key=previous.identity_key, revision=2, basis={}))
        db.flush()
        row['actual'].update(profit='3000.05', expense_groups={})
        precise = enrich(db, user, '2026-10', {'items': [row]})['items'][0]
        assert precise['actual_profit_per_unit'] == '210.00'  # round only after subtracting the six-decimal FF cost
        missing = enrich(db, user, '2026-09', {'items': [{'sku_id': 'alpha', 'provider': 'wb', 'factor': None}]})['items'][0]
        assert missing['file_plan']['price'] is None and missing['actual_minus_plan'] is None and missing['fulfillment']['per_unit'] is None


@pytest.mark.parametrize('reason', ['closed_month', 'existing_manual_cost'])
def test_cost_application_preserves_closed_months_and_manual_evidence(stand, reason):
    from apps.api.pnl_models import PnlMonth
    client, engine, user, source = stand
    with Session(engine) as db:
        if reason == 'closed_month': db.add(PnlMonth(tenant_id='one', month=date(2026, 10, 1), status='closed'))
        else:
            db.add(Cost(tenant_id='one', sku_id='alpha', version=1, effective_on=date(2026, 10, 1), state='confirmed',
                unit='шт', unit_cost=99, source_ref='human:explicit', lines=[], snapshot={}, request_key=str(uuid4()), request_hash='a'*64, created_by='human'))
        db.commit()
    run = capture(engine, source)
    preview = client.get('/v3/finance/source-runs/'+run).json()
    cost = next(r for r in preview['rows'] if r['kind'] == 'cost' and r['article'] == 'изделие альфа')
    assert cost['reason'] == reason and not cost['can_apply']
    response, _ = accept(client, run); assert response.status_code == 200
    with Session(engine) as db:
        assert count(db, Cost) == (0 if reason == 'closed_month' else 1)


def test_confirmed_onec_factor_agrees_with_catalog_but_conflicts_need_review(stand):
    from apps.api.workspace_models import ProductLink
    client, engine, user, source = stand
    with Session(engine) as db:
        # Numerically equal 1 and 1.000000 are one candidate, not a conflict.
        db.add(SKU(id='component', tenant_id='one', code='COMP', name='Тестовый компонент', category='', stock=0, cost=0, price=0, is_component=True))
        db.add(ProductLink(tenant_id='one', system='onec', account='alpha', external_id='00-00000001',
            sku_id='alpha', unit_factor=Decimal('1.000000'), status='confirmed', confirmed_by='synthetic'))
        db.add(ProductLink(tenant_id='one', system='onec', account='component', external_id='00-00000003',
            sku_id='component', unit_factor=Decimal('2.000000'), status='confirmed', confirmed_by='synthetic'))
        db.commit()
    run = capture(engine, source)
    with Session(engine) as db:
        alpha = db.scalar(select(Link).where(Link.internal_key == 'изделие альфа'))
        assert alpha.status == 'confirmed_claude'
        component = db.scalar(select(Link).where(Link.internal_key == 'несвязанный'))
        assert component.status == 'confirmed_claude' and component.factor == 2
    response, _ = accept(client, run)
    assert response.status_code == 200, response.text
    with Session(engine) as db:
        assert db.scalar(select(Cost).where(Cost.sku_id == 'component')).unit_cost == 35


def test_rejection_survives_download_and_stale_link_hash_cannot_apply(stand):
    client, engine, user, source = stand
    run = capture(engine, source)
    original = client.get('/v3/finance/source-runs/'+run).json()
    link = next(r for r in client.get('/v3/finance/unit-links').json()['items'] if r['name'] == 'изделие альфа')
    response = client.patch('/v3/finance/unit-links/'+link['id'], json={'version': link['version'], 'action': 'reject'})
    assert response.status_code == 200
    rejected = client.post('/v3/finance/source-runs/'+run+'/apply', json={'source_version': 1, 'preview_hash': original['preview_hash'],
        'selected_rows': [r['id'] for r in original['rows'] if r['selected_default']], 'request_key': str(uuid4())})
    assert rejected.status_code == 409
    capture(engine, source)
    with Session(engine) as db:
        assert db.get(Link, link['id']).status == 'rejected'
        assert count(db, Cost) == count(db, FFNorm) == 0


@pytest.mark.parametrize('code', ['invalid_workbook', 'source_access_required'])
def test_source_failures_record_terminal_error_without_applying(stand, code):
    client, engine, user, source = stand
    lease = jobs.claim_job(engine, source_id=source, tenant='one')
    def failed(_document, _path): raise SourceDownloadError(code)
    assert jobs.process_one(engine, lease, fetch=failed)['state'] == 'failed'
    history = client.get('/v3/finance/linked-sources/'+source+'/runs').json()
    assert history['jobs'][0]['state'] == 'failed' and history['jobs'][0]['error_code'] == code
    with Session(engine) as db:
        assert db.get(Source, source).last_error_code == code
        assert count(db, Run) == count(db, Cost) == 0
