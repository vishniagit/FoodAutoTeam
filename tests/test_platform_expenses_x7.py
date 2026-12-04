"""Offline X7 workflow contracts, including payroll and tenant boundaries."""
from datetime import date
from decimal import Decimal
from uuid import uuid4
import socket
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_platform_finance_input import client as base_client, expense, grant
from apps.api.domains.platform_v3 import expenses
from apps.api.opex_models import CashRule, OpexEntry, CashRecurring
from apps.api.models import Audit, now
from apps.api.pnl_models import PnlMonth


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs): raise AssertionError('X7: external network forbidden')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)


@pytest.fixture
def client(base_client):
    base_client.app.include_router(expenses.router, prefix='/v3')
    return base_client


def recurring(**changes):
    return {'id': str(uuid4()), 'amount': '900.00', 'account': 'manual', 'category_code': 'rent',
        'kind': 'opex', 'day_of_month': 31, 'starts_on': '2026-11-01', 'ends_on': '2027-02-28',
        'counterparty': 'Арендодатель', **changes}


def test_recurring_idempotency_effective_amount_pause_resume_and_audit(client):
    body = recurring()
    created = client.post('/v3/finance/recurring', json=body)
    assert created.status_code == 201, created.text
    row = created.json(); assert row['created'] == 4
    assert client.post('/v3/finance/recurring', json=body).json()['unchanged']
    assert client.post('/v3/finance/recurring', json={**body, 'amount': '1.00'}).status_code == 409
    path = '/v3/finance/recurring/' + row['id']
    updated = client.put(path, json={'version': 1, 'effective_on': '2026-12-01', 'amount': '1000.01'})
    assert updated.status_code == 200, updated.text
    with Session(client.app.state.engine) as db:
        entries = list(db.scalars(select(OpexEntry).where(OpexEntry.source_key.is_not(None)).order_by(OpexEntry.day)))
        assert [str(r.day) for r in entries] == ['2026-11-30','2026-12-31','2027-01-31','2027-02-28']
        assert [r.amount for r in entries] == [Decimal('900'), *[Decimal('1000.01')]*3]
    assert client.put(path, json={'version': 1,'effective_on': '2026-12-01','active': False}).status_code == 409
    assert client.delete(path, params={'version': 2, 'effective_on': '2026-12-01'}).status_code == 200
    assert not client.get('/v3/finance/recurring').json()['items'][0]['active']
    assert client.put(path, json={'version': 3,'effective_on': '2027-01-01','active': True}).status_code == 200
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(OpexEntry).where(OpexEntry.source_key.is_not(None))) == 4
        assert {'cash.recurring_created','cash.recurring_updated'} <= set(db.scalars(select(Audit.action)))


def test_recurring_salary_closed_month_and_tenant(client):
    salary = recurring(category_code='salary', kind='salary')
    assert client.post('/v3/finance/recurring', json=salary).status_code == 403
    grant(client)
    result = client.post('/v3/finance/recurring', json=salary)
    assert result.status_code == 201, result.text
    identity = result.json()['id']
    client.app.state.user['id'] = 'no-grant'
    assert client.get('/v3/finance/recurring').json()['items'] == []
    assert client.put('/v3/finance/recurring/'+identity, json={'version':1,'effective_on':'2026-12-01','active':False}).status_code == 404
    client.app.state.user['id'] = 'owner'
    with Session(client.app.state.engine) as db:
        db.add(PnlMonth(tenant_id='p14',month=date(2026,12,1),status='closed'))
        db.commit()
    assert client.put('/v3/finance/recurring/'+identity, json={'version':1,'effective_on':'2026-12-01','active':False}).status_code == 409
    assert client.post('/v3/finance/recurring', json=recurring()).status_code == 409
    client.app.state.user['tenant_id'] = 'other'
    assert client.get('/v3/finance/recurring').json()['items'] == []


def test_recurring_salary_normalization_preserves_idempotency(client):
    grant(client)
    body=recurring(category_code='salary',kind='opex')
    result=client.post('/v3/finance/recurring',json=body)
    assert result.status_code==201,result.text
    assert result.json()['kind']=='salary'
    assert client.post('/v3/finance/recurring',json=body).json()['unchanged']
    with Session(client.app.state.engine) as db:
        assert all(r.kind=='salary' for r in db.scalars(select(OpexEntry).where(OpexEntry.source_key.is_not(None))))


def history(client, code='rent', counterparty='Поставщик', count=3, note='Услуги'):
    for i in range(count):
        assert client.post('/v3/expenses', json=expense(category_code=code, counterparty=counterparty,
            note=note, paid_on='2026-10-02', period='2026-10-01')).status_code == 201


def draft(client, **changes):
    return client.post('/v3/expenses/suggest', json={'paid_on':'2026-11-03','amount':'123.45','account':'manual',
        'counterparty':'Поставщик','note':'Услуги', **changes})


def test_suggestion_precedence_history_threshold_and_normalization(client):
    history(client, count=2)
    assert draft(client).json() is None
    history(client, count=1)
    assert draft(client).json()['source'] == 'history'
    history(client, code='services', count=1)
    assert draft(client).json()['confidence'] == .75
    history(client, code='services', count=1)
    assert draft(client).json() is None
    with Session(client.app.state.engine) as db:
        db.add(CashRule(tenant_id='p14',match_text='поставщик',category_code='services',kind='opex'))
        db.commit()
    assert draft(client).json()['source'] == 'rule'
    assert draft(client).json()['category_code'] == 'services'


def test_suggestions_private_rules_history_tenant_and_recurring(client):
    assert client.post('/v3/finance/recurring', json=recurring(amount='123.45')).status_code == 201
    assert draft(client).json()['source'] == 'recurring'
    with Session(client.app.state.engine) as db:
        db.add(CashRule(tenant_id='other',match_text='поставщик',category_code='services',kind='opex'))
        db.add(CashRule(tenant_id='p14',match_text='поставщик',category_code='salary',kind='salary'))
        db.commit()
    assert draft(client).json() is None
    grant(client)
    assert draft(client).json()['category_code'] == 'salary'
    private = client.post('/v3/expenses',json=expense(category_code='salary',kind='salary')).json()
    client.app.state.user['id'] = 'no-grant'
    assert client.get('/v3/expenses/suggestions', params={'ids':private['id']}).json()['items'] == []
    assert client.get('/v3/expenses/quick-defaults').json()['last'] is None
    client.app.state.user['tenant_id'] = 'other'
    assert draft(client).json()['source'] == 'rule'
    assert client.get('/v3/expenses/suggestions', params={'ids':private['id']}).json()['items'] == []


def test_rule_selected_preview_staleness_audit_and_use(client):
    rows = [client.post('/v3/expenses',json=expense(counterparty='Сервис')).json() for _ in range(3)]
    body = {'items':[{'id':rows[0]['id'],'version':1}], 'condition':'counterparty','category_code':'services'}
    observed = client.post('/v3/expenses/rules/preview',json=body)
    assert observed.status_code == 200, observed.text
    preview = observed.json()
    assert preview['count'] == 3 and preview['additional_count'] == 2 and preview['amount'] == '370.35'
    result = client.post('/v3/expenses/rules',json={**body,'preview_hash':preview['preview_hash']})
    assert result.status_code == 201, result.text
    assert draft(client,counterparty='Сервис').json()['source'] == 'rule'
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(Audit).where(Audit.action=='cash.rule_created')) is not None
    assert client.post('/v3/expenses/rules',json={**body,'preview_hash':preview['preview_hash']}).status_code == 409
    client.app.state.user['tenant_id'] = 'other'
    assert client.post('/v3/expenses/rules/preview',json=body).status_code == 404


def test_empty_summary_quick_defaults_destinations_and_roles(client):
    assert client.get('/v3/expenses/summary?period=2000-01').json()['has_data'] is False
    assert client.get('/v3/expenses/suggestions?period=2000-01').json()['items'] == []
    assert client.get('/v3/expenses/quick-defaults').json()['last']['id'] == 'legacy'
    row = client.post('/v3/expenses',json=expense()).json()
    assert client.get('/v3/expenses/quick-defaults').json()['last']['id'] == row['id']
    dest = client.get('/v3/expenses/'+row['id']+'/destinations').json()
    assert dest['pnl']['code'] == 'company_opex' and dest['cashflow']['code'] == 'opex'
    linked = client.get('/v3/expenses?period=2026-11&pnl_code=company_opex').json()
    assert {r['id'] for r in linked['items']} == {'legacy',row['id']}
    client.app.state.user['roles'] = ['marketplace_manager']
    for path in ('/v3/finance/recurring','/v3/expenses/quick-defaults','/v3/expenses/source-review',
        '/v3/expenses/suggestions?period=2026-11','/v3/expenses/summary?period=2026-11'):
        assert client.get(path).status_code == 403


def test_accept_suggestions_preview_sum_atomic_stale_closed_and_audit(client):
    rows = [client.post('/v3/expenses',json=expense(kind='unclassified', category_code='', counterparty='Проверка')).json() for _ in range(5)]
    with Session(client.app.state.engine) as db:
        db.add(CashRule(tenant_id='p14', match_text='проверка', category_code='rent', kind='opex'));db.commit()
    suggestions = client.get('/v3/expenses/suggestions?period=2026-11').json()
    assert len(suggestions['items']) == 6
    assert next(item for item in suggestions['items'] if item['expense']['id'] == 'legacy')['suggestion'] is None
    body = {'items':[{'id':r['id'],'version':r['version']} for r in rows]}
    preview = client.post('/v3/expenses/suggestions/preview',json=body)
    assert preview.status_code == 200, preview.text
    assert preview.json()['count'] == 5 and preview.json()['amount'] == '617.25'
    accepted = client.post('/v3/expenses/suggestions/accept',json={**body,'preview_hash':preview.json()['preview_hash']})
    assert accepted.status_code == 200, accepted.text
    assert [item['expense']['id'] for item in client.get('/v3/expenses/suggestions?period=2026-11').json()['items']] == ['legacy']
    assert client.post('/v3/expenses/suggestions/accept',json={**body,'preview_hash':preview.json()['preview_hash']}).status_code == 409
    with Session(client.app.state.engine) as db:
        assert len(list(db.scalars(select(Audit).where(Audit.action=='cash.updated')))) == 5


def test_source_mapping_missing_date_skip_and_immutable_evidence(client):
    from apps.api.finance_source_models import FinancialLinkedSource as Source, FinancialSourceRun as Run, FinancialSourceJob as Job, FinancialSourceItem as Item
    from apps.api.services import finance_sources_review as review
    from test_finance_linked_sources import operation, parsed
    grant(client)
    with Session(client.app.state.engine) as db:
        source = Source(tenant_id='p14',document_id='fixture',url='https://example.invalid',name='Источник',
            owner_subject='owner',owner_roles=['head'],configuration={'private':True})
        db.add(source);db.flush()
        raw = parsed(operation(label='разовые',paid_on=None,uid=None))
        raw['operations'][0].update(account='manual',category_code='',kind='unclassified')
        current = review.build_preview(db,source,raw)
        job = Job(tenant_id='p14',source_id=source.id,source_version=1,slot_key='fixture',state='done',next_attempt_at=now())
        db.add(job);db.flush()
        run = Run(tenant_id='p14',source_id=source.id,source_version=1,job_id=job.id,raw_hash='a'*64,
            content_hash='b'*64,preview_hash=current['preview_hash'],summary=current['summary'],snapshot={**current,'parsed':raw})
        db.add(run);db.flush();source.latest_run_id=run.id;identity=run.id;original=run.snapshot;db.commit()
        pending=current['rows'][0]
        db.add(Item(tenant_id='p14',source_id=source.id,identity_key=pending['id'],target_type='operation',
            target_id='',target_version=0,source_fingerprint='a'*64,last_source=pending['after'],
            source_ref={**pending['after']['source'],'pending_initial_review':True}))
        source.initial_accepted_at=now();db.commit()
    def errors():
        result=client.get('/v3/expenses/source-review');assert result.status_code==200,result.text
        return result.json()['items']
    error = errors()[0]
    body = {'source_version':error['source_version'],'preview_hash':error['preview_hash'],'row_id':error['row']['id'],'action':'map','category_code':'services'}
    response = client.post('/v3/finance/source-runs/'+identity+'/resolve',json=body)
    assert response.status_code == 200,response.text
    assert response.json()['rows'][0]['after']['category_code']=='services'
    assert client.post('/v3/finance/source-runs/'+identity+'/resolve',json=body).status_code==409
    error=errors()[0]
    assert error['explanation']=='Нет даты платежа'
    body.update(source_version=error['source_version'],preview_hash=error['preview_hash'],row_id=error['row']['id'],action='date',paid_on='2026-10-15')
    response=client.post('/v3/finance/source-runs/'+error['run_id']+'/resolve',json=body)
    assert response.status_code==200,response.text
    assert response.json()['rows'][0]['after']['paid_on']=='2026-10-15' and response.json()['rows'][0]['can_apply']
    assert response.json()['rows'][0]['id']==pending['id']
    assert errors()==[]
    skipped=client.post('/v3/finance/source-runs/'+response.json()['run_id']+'/resolve',json={
        'source_version':response.json()['source_version'],'preview_hash':response.json()['preview_hash'],
        'row_id':pending['id'],'action':'skip'})
    assert skipped.status_code==200,skipped.text
    assert skipped.json()['rows']==[] and errors()==[]
    with Session(client.app.state.engine) as db:
        assert db.get(Run,identity).snapshot==original
        assert db.scalar(select(Item).where(Item.identity_key==pending['id'])).removed
        assert db.scalar(select(CashRule).where(CashRule.match_text.like('статья:%'))).category_code=='services'
        assert 'finance.source_row_resolved' in set(db.scalars(select(Audit.action)))
    client.app.state.user['id']='no-grant'
    assert errors()==[]
    assert client.post('/v3/finance/source-runs/'+response.json()['run_id']+'/resolve',json=body).status_code==403


def test_history_exact_seventy_percent_and_expired_history(client):
    history(client,count=7)
    history(client,code='services',count=3)
    assert draft(client).json()['confidence']==.7
    with Session(client.app.state.engine) as db:
        for row in db.scalars(select(OpexEntry).where(OpexEntry.counterparty=='Поставщик')):
            row.day=date(2024,10,2);row.period=date(2024,10,1)
        db.commit()
    assert draft(client).json() is None


@pytest.mark.parametrize('condition,value', [('description','услуги'),('account','manual')])
def test_selected_description_and_account_rules(client,condition,value):
    rows=[client.post('/v3/expenses',json=expense(counterparty='Разные '+str(i),note='Услуги офиса')).json() for i in range(2)]
    body={'items':[{'id':r['id'],'version':1} for r in rows], 'condition':condition,'value':value,'category_code':'services'}
    result=client.post('/v3/expenses/rules/preview',json=body)
    assert result.status_code==200,result.text
    saved=client.post('/v3/expenses/rules',json={**body,'preview_hash':result.json()['preview_hash']})
    assert saved.status_code==201,saved.text
    suggestion=draft(client,counterparty='Новый',note='Услуги склада').json()
    assert suggestion['source']=='rule' and suggestion['category_code']=='services'


def test_accept_all_rolls_back_open_rows_when_another_month_is_closed(client):
    rows=[client.post('/v3/expenses',json=expense(kind='unclassified',category_code='',counterparty='Общие',
        paid_on='2026-'+month+'-02',period='2026-'+month+'-01')).json() for month in ('11','10')]
    with Session(client.app.state.engine) as db:
        db.add(CashRule(tenant_id='p14',match_text='общие',category_code='rent',kind='opex'))
        db.add(PnlMonth(tenant_id='p14',month=date(2026,10,1),status='closed'));db.commit()
    body={'items':[{'id':r['id'],'version':1} for r in rows]}
    preview=client.post('/v3/expenses/suggestions/preview',json=body).json()
    result=client.post('/v3/expenses/suggestions/accept',json={**body,'preview_hash':preview['preview_hash']})
    assert result.status_code==409,result.text
    with Session(client.app.state.engine) as db:
        observed=list(db.scalars(select(OpexEntry).where(OpexEntry.id.in_([r['id'] for r in rows]))))
        assert all(r.version==1 and r.kind=='unclassified' for r in observed)
        assert db.scalar(select(Audit).where(Audit.action=='cash.updated')) is None


def test_recurring_migration_roundtrip(tmp_path):
    import importlib.util
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect, text
    path='apps/api/migrations/versions/x7a1b2c3d4e5_recurring_controls.py'
    spec=importlib.util.spec_from_file_location('x7_migration',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    with engine.begin() as connection:
        connection.execute(text('CREATE TABLE cash_recurring (id TEXT PRIMARY KEY, amount NUMERIC NOT NULL)'))
        connection.execute(text("INSERT INTO cash_recurring VALUES ('existing',12.34)"))
        with Operations.context(MigrationContext.configure(connection)):
            module.upgrade()
            assert connection.execute(text('SELECT active,counterparty FROM cash_recurring')).one()==(1,'')
            module.downgrade()
        assert {c['name'] for c in inspect(connection).get_columns('cash_recurring')}=={'id','amount'}
        assert connection.execute(text('SELECT amount FROM cash_recurring')).scalar()==12.34
    engine.dispose()


def test_summary_and_review_include_legacy_expense_without_article(client):
    with Session(client.app.state.engine) as db:
        db.add(OpexEntry(tenant_id='p14', day=date(2026, 10, 7), period=date(2026, 9, 1),
                        account='manual', category='Не разнесено', category_code='', direction='out', kind='opex',
                        amount=Decimal('120.00'), review=False, created_by='legacy'))
        db.commit()
    summary = client.get('/v3/expenses/summary?period=2026-09').json()
    assert summary['unresolved'] == 1
    assert Decimal(summary['items'][0]['amount']) == Decimal('120.00')
    review = client.get('/v3/expenses/suggestions?period=2026-09').json()
    assert review['count'] == summary['unresolved']
    assert client.get('/v3/expenses/summary?period=2026-10').json()['unresolved'] == 0
