"""Linked finance acceptance uses disposable data and fake downloads only."""
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4
import json
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from apps.api.main import app as registered_app  # register domain metadata
from apps.api.models import Base
from apps.api.security import actor
from apps.api.workspace_models import Employee
from apps.api.opex_models import CashPayrollGrant, CashAccount, OpexEntry, CashMonthlyPlan
from apps.api.calculation_models import CalculationImport, CalculationSourceRow
from apps.api.finance_source_models import FinancialLinkedSource as Source, FinancialSourceJob as Job, FinancialSourceRun as Run, FinancialSourceApplication as Application
from apps.api.domains.platform_v3 import router
from apps.api.services import finance_sources as service, finance_sources_jobs as jobs, finance_sources_review as review, cash_ledger as cash
from apps.api.services.finance_sources_download import download, google_document, SourceDownloadError, MAX_BYTES
from apps.api.services.finance_source_access import SERVICE_ID, payroll_delegate_allowed, worker_scope
from apps.api.services.cash_import import digest
from apps.api.services import calculation_import, cash_import

ROOT='/v3/finance/sources'
RUNS='/v3/finance/source-runs'
URL='https://docs.google.com/spreadsheets/d/19Ht20sFn7zjRpRzZvLX4FgQA62E-dPuyaJ3RhV-VMkk/edit#gid=0'
OWNER={'id':'linked-owner','tenant_id':'one','roles':['head'],'demo':False}


@pytest.fixture
def linked(tmp_path,monkeypatch):
    engine=create_engine('sqlite:///'+str(tmp_path/'linked.db'),connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(Employee(tenant_id='one',subject=OWNER['id'],name='Synthetic owner',roles=['head'],active=True))
        db.add(CashPayrollGrant(tenant_id='one',subject_hash=sha256(OWNER['id'].encode()).hexdigest(),source_ref='Explicit synthetic grant'))
        db.add(CashAccount(tenant_id='one',code='t-bank',name='Synthetic account',opening_on=date(2026,1,1),opening_balance=0,opening_verified=False))
        cash.seed(db,'one');db.commit()
    user=dict(OWNER);app=FastAPI();app.state.engine=engine;app.include_router(router);app.dependency_overrides[actor]=lambda:user
    state={'parsed':parsed(operation()),'book':{'sheets':[{'name':'план затрат','rows':[]}]},'calls':0}
    monkeypatch.setattr(calculation_import,'read_linked_file',lambda *_a,**_k:deepcopy(state['book']))
    def read(_path,document,**_kwargs):
        result=deepcopy(state['parsed'])
        for item in result['operations']:item['source']['document']=document
        return result
    monkeypatch.setattr(cash_import,'read_linked_statement',read)
    def fetch(_document,target):
        state['calls']+=1;target.write_bytes(b'PK\x03\x04fixture');return {'raw_hash':digest(state['parsed']),'bytes':11}
    state['fetch']=fetch
    with TestClient(app) as client:yield client,engine,user,state
    engine.dispose()


def operation(amount='100.00', *, uid='bank-1', line=3, period='2026-10-01', paid_on='2026-10-15', label='услуги', plan=False):
    return {'paid_on':None if plan else paid_on,'period':period,'amount':amount,'account':'' if plan else 't-bank','direction':'out',
        'kind':'opex','category_code':'services','category':label,'counterparty':'' if plan else 'Synthetic LLC','note':'','planned':plan,'review':False,
        'source':{'document':'test','sheet':'план затрат' if plan else 'затраты факт','line':line,'article_label':label,**({'operation_id':uid} if uid else {})},'issues':[]}


def parsed(*operations):
    return {'operations':list(operations),'issues':[],'accounts':[],'balances':[],'reports':[],'semantic_errors':[],
        'profile_metadata':{'reader_version':'synthetic-v1'}}


def create(client,**extra):
    response=client.post(ROOT,json={'name':'Synthetic financial workbook','url':URL,**extra})
    assert response.status_code==201,response.text
    return response.json()


def capture(engine,state):
    lease=jobs.claim_job(engine)
    assert lease
    result=jobs.process_one(engine,lease,fetch=state['fetch'])
    assert result['state']=='succeeded',result
    return result['run_id']


def sync(client,engine,state,source):
    response=client.post(ROOT+'/'+source['id']+'/sync',json={'version':source['version'],'request_key':str(uuid4())})
    assert response.status_code==202,response.text
    return capture(engine,state)


def preview(client,run):
    response=client.get(RUNS+'/'+run+'/preview');assert response.status_code==200,response.text
    return response.json()


def apply(client,source,run,rows,activate=True,key=None):
    return client.post(RUNS+'/'+run+'/apply',json={'source_version':source['version'],'preview_hash':rows['preview_hash'],
        'selected_rows':[row['id'] for row in rows['rows'] if row['selected_default']], 'activate':activate,'request_key':key or str(uuid4())})


def test_initial_preview_is_private_and_never_posts_until_accepted_then_replays_once(linked):
    client,engine,user,state=linked
    source=create(client);assert not source['enabled'] and source['job']['state']=='queued'
    assert create(client)['id']==source['id']
    run=capture(engine,state);data=preview(client,run)
    assert data['summary']['new']==1
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(OpexEntry))==0
    key=str(uuid4());response=apply(client,source,run,data,key=key)
    assert response.status_code==200,response.text
    assert response.json()['created']==1 and response.json()['enabled']
    assert apply(client,source,run,data,key=key).json()==response.json()
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(OpexEntry))==1
        assert db.scalar(select(func.count()).select_from(Application))==1
        assert db.scalar(select(func.count()).select_from(CashPayrollGrant))==1
    user['id']='other-finance';user['roles']=['finance']
    assert client.get(RUNS+'/'+run+'/preview').status_code==403
    assert client.get(ROOT).status_code==200  # aggregate cards contain no payroll data
    assert client.get(ROOT).json()['items'][0]['url']==''
    assert client.get(ROOT).json()['items'][0]['account_mapping']=={}
    user['tenant_id']='other'
    assert client.get(RUNS+'/'+run+'/preview').status_code==404


def test_active_source_only_adds_known_new_rows_and_preserves_manual_changes(linked):
    from apps.api.domains.cash_ledger import Edit
    client,engine,user,state=linked
    source=create(client);run=capture(engine,state);data=preview(client,run)
    response=apply(client,source,run,data);assert response.status_code==200,response.text
    source=client.get(ROOT).json()['items'][0]
    state['parsed']=parsed(operation(),operation('200.00',uid='bank-2',line=4,paid_on='2026-10-16'))
    sync(client,engine,state,source)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(OpexEntry))==2
        target=db.scalar(select(OpexEntry).where(OpexEntry.amount==100))
        body=Edit(**{**review.existing_operation(target),'amount':'120.00','version':target.version})
        cash.write(db,user,body,identity=target.id);db.commit();identity=target.id
    state['parsed']=parsed(operation('130.00'),operation('200.00',uid='bank-2',line=4,paid_on='2026-10-16'))
    run=sync(client,engine,state,source);data=preview(client,run)
    row=next(row for row in data['rows'] if row['after']['amount']=='130.00')
    assert row['action']=='conflict' and row['reason']=='manual_changed' and not row['selected_default']
    with Session(engine) as db:assert db.get(OpexEntry,identity).amount==120
    body={'source_version':source['version'],'preview_hash':data['preview_hash'],'selected_rows':[row['id']],'activate':True,'request_key':str(uuid4())}
    response=client.post(RUNS+'/'+run+'/apply',json=body)
    assert response.status_code==200,response.text
    with Session(engine) as db:assert db.get(OpexEntry,identity).amount==130


def test_initial_legacy_plan_bridge_does_not_duplicate_or_delete_other_periods(linked):
    client,engine,_user,state=linked
    legacy=str(uuid4())
    with Session(engine) as db:
        db.add(CalculationImport(id=legacy,tenant_id='one',name='Old workbook',source_ref=URL,fingerprint='a'*64,metadata_snapshot={},created_by='fixture'))
        db.add(CalculationSourceRow(tenant_id='one',import_id=legacy,position=0,kind='budget',sheet='план затрат',source_line=5,
            payload={'raw':{'A':'услуги'}},issues=[],status='review',resolution={}))
        for period,document,amount in [('2026-05-01',legacy,'50'),('2026-10-01',legacy,'100'),('2026-10-01','other-document','999')]:
            db.add(CashMonthlyPlan(tenant_id='one',period=date.fromisoformat(period),amount=Decimal(amount),category_code='services',
                category='Legacy dictionary title',kind='opex',source_key=digest([period,document]),source={'document':document,'sheet':'план затрат','line':5},issues=[]))
        db.commit()
    state['parsed']=parsed(operation(plan=True,line=5))
    source=create(client,legacy_import_id=legacy);run=capture(engine,state);data=preview(client,run)
    assert data['summary']['unchanged']==1 and data['summary']['new']==0
    response=apply(client,source,run,data)
    assert response.status_code==200,response.text
    assert response.json()['created']==0
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(CashMonthlyPlan))==3
        assert sum(db.scalars(select(CashMonthlyPlan.amount)))==Decimal('1149')


def test_owner_grant_revocation_fences_worker_and_context_cannot_be_forged(linked):
    client,engine,_user,state=linked;source=create(client)
    with Session(engine) as db:
        row=db.get(Source,source['id']);fake={'id':SERVICE_ID,'tenant_id':'one','roles':['finance'],'_payroll':True}
        assert not payroll_delegate_allowed(db,fake)
        with worker_scope(row):assert payroll_delegate_allowed(db,fake)
        grant=db.scalar(select(CashPayrollGrant));db.delete(grant);db.commit()
    assert jobs.claim_job(engine) is None
    assert state['calls']==0
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Run))==0
        assert db.scalar(select(Job)).error_code=='owner_access_revoked'


def test_old_preview_and_config_change_cannot_overwrite_newer_snapshot(linked):
    client,engine,_user,state=linked;source=create(client)
    first=capture(engine,state);old=preview(client,first)
    state['parsed']=parsed(operation('200.00'))
    second=sync(client,engine,state,source)
    assert second!=first
    assert apply(client,source,first,old).status_code==409
    patch=client.patch(ROOT+'/'+source['id'],json={'version':source['version'],'account_mapping':{'t-bank':'manual'}})
    assert patch.status_code==200,patch.text
    data=preview(client,second)
    assert data['stale'] and not data['can_apply']


def test_factual_cutoff_excludes_future_and_review_rows(linked):
    client,engine,_user,state=linked
    future=operation('200',uid='future',paid_on=str(date.today()+timedelta(days=1)));future['planned']=True
    invalid=operation('300',uid='invalid',paid_on='2026-10-20');invalid['issues']=[{'code':'date_year_corrected'}]
    state['parsed']=parsed(operation(),future,invalid)
    source=create(client);run=capture(engine,state)
    data=preview(client,run)
    assert data['factual_data_date']=='2026-10-15'
    assert client.get(ROOT).json()['items'][0]['factual_data_date']=='2026-10-15'


@pytest.mark.parametrize('url',['http://docs.google.com/spreadsheets/d/abc123456789/edit','https://docs.google.com.evil.test/spreadsheets/d/abc123456789/edit','https://user:secret@docs.google.com/spreadsheets/d/abc123456789/edit','https://127.0.0.1/spreadsheets/d/abc123456789/edit','file:///etc/passwd'])
def test_only_real_google_document_links_are_accepted(url):
    with pytest.raises(SourceDownloadError):google_document(url)


def test_download_rejects_redirect_to_internal_and_oversized_payload_without_saving(tmp_path):
    requests=[]
    def redirect(request):
        requests.append(str(request.url));return httpx.Response(302,headers={'location':'http://127.0.0.1/private'})
    with pytest.raises(SourceDownloadError,match='unsafe_redirect'):
        download('abc123456789',tmp_path/'a.xlsx',transport=httpx.MockTransport(redirect))
    assert len(requests)==1 and not (tmp_path/'a.xlsx').exists()
    with pytest.raises(SourceDownloadError,match='source_too_large'):
        download('abc123456789',tmp_path/'b.xlsx',transport=httpx.MockTransport(lambda _:httpx.Response(200,headers={'Content-Length':str(MAX_BYTES+1)})))
    with pytest.raises(SourceDownloadError,match='source_access_required'):
        download('abc123456789',tmp_path/'c.xlsx',transport=httpx.MockTransport(lambda _:httpx.Response(200,headers={'Content-Type':'text/html'},text='<html>Login</html>')))


def test_download_streams_with_safe_redirect_and_hashes_actual_bytes(tmp_path):
    body=b'PK\x03\x04synthetic-workbook'
    def server(request):
        if request.url.host=='docs.google.com':return httpx.Response(302,headers={'location':'https://doc-test-sheets.googleusercontent.com/export/abc'})
        return httpx.Response(200,content=body)
    target=tmp_path/'source.xlsx';result=download('abc123456789',target,transport=httpx.MockTransport(server))
    assert target.read_bytes()==body and result['raw_hash']==sha256(body).hexdigest()


def test_initial_unselected_historical_rows_never_become_automatic_new_rows(linked):
    client,engine,_user,state=linked;source=create(client);run=capture(engine,state);data=preview(client,run)
    body={'source_version':source['version'],'preview_hash':data['preview_hash'],'selected_rows':[],
        'activate':True,'request_key':str(uuid4())}
    response=client.post(RUNS+'/'+run+'/apply',json=body);assert response.status_code==200,response.text
    source=client.get(ROOT).json()['items'][0]
    again=sync(client,engine,state,source);reviewed=preview(client,again)
    assert reviewed['rows'][0]['reason']=='initial_review_required' and not reviewed['rows'][0]['selected_default']
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(OpexEntry))==0


def test_moved_and_changed_payment_without_uid_is_not_auto_imported_as_second_fact(linked):
    client,engine,_user,state=linked;state['parsed']=parsed(operation(uid=None))
    source=create(client);run=capture(engine,state);data=preview(client,run)
    assert apply(client,source,run,data).status_code==200
    source=client.get(ROOT).json()['items'][0]
    state['parsed']=parsed(operation('130.00',uid=None,line=19))
    run=sync(client,engine,state,source);data=preview(client,run)
    assert {row['reason'] for row in data['rows']}=={'possible_source_correction','missing_from_source'}
    assert not any(row['selected_default'] for row in data['rows'])
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(OpexEntry))==1
        assert db.scalar(select(OpexEntry.amount))==100


@pytest.mark.parametrize(('account', 'paid_on', 'blocked'), [
    ('t-bank', '2026-10-22', True),
    ('t-bank', '2026-10-23', False),
    ('manual', '2026-10-15', False),
])
def test_missing_fact_matches_amount_within_window_only_on_same_account(linked, account, paid_on, blocked):
    client, engine, _user, state = linked
    source = create(client)
    run = capture(engine, state)
    assert apply(client, source, run, preview(client, run)).status_code == 200
    source = client.get(ROOT).json()['items'][0]
    new = operation(uid='later', paid_on=paid_on, line=4)
    new['account'] = account
    state['parsed'] = parsed(new)
    run = sync(client, engine, state, source)
    candidate = next(row for row in preview(client, run)['rows'] if row['action'] != 'unchanged'
                     and row['reason'] != 'missing_from_source')
    assert (candidate['reason'] == 'possible_source_correction') is blocked
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(OpexEntry)) == (1 if blocked else 2)


def test_missing_dated_plans_do_not_block_new_fact_and_can_be_acknowledged_together(linked):
    client, engine, _user, state = linked
    first = operation(uid='planned-1')
    second = operation('120.00', uid='planned-2', line=4)
    first['planned'] = second['planned'] = True
    state['parsed'] = parsed(first, second)
    source = create(client)
    initial = capture(engine, state)
    first_preview = preview(client, initial)
    response = client.post(RUNS+'/'+initial+'/apply', json={
        'source_version': source['version'], 'preview_hash': first_preview['preview_hash'],
        'selected_rows': [row['id'] for row in first_preview['rows']], 'activate': True, 'request_key': str(uuid4()),
    })
    assert response.status_code == 200, response.text
    source = client.get(ROOT).json()['items'][0]
    state['parsed'] = parsed(operation(uid='actual'))
    run = sync(client, engine, state, source)
    data = preview(client, run)
    missing = [row['id'] for row in data['rows'] if row['reason'] == 'missing_from_source']
    assert len(missing) == 2
    with Session(engine) as db:
        assert db.scalar(select(OpexEntry.amount).where(OpexEntry.planned.is_(False))) == 100
    response = client.post(RUNS+'/'+run+'/apply', json={
        'source_version': source['version'], 'preview_hash': data['preview_hash'],
        'selected_rows': missing, 'activate': False, 'request_key': str(uuid4()),
    })
    assert response.status_code == 200, response.text
    with Session(engine) as db:
        assert len(list(db.scalars(select(review.Item).where(review.Item.removed.is_(True))))) == 2
        assert service.latest_valid_plan(db, OWNER)['id'] == initial


def test_plan_raw_labels_are_distinct_and_scoped_rules_win_standardized_category(linked):
    client,engine,_user,state=linked
    first=operation(plan=True,label='Услуги');second=operation('200',plan=True,label='Услуги',line=4)
    first['source']['label']='Услуги проект А';second['source']['label']='Услуги проект Б'
    state['parsed']=parsed(first,second)
    source=create(client);run=capture(engine,state);data=preview(client,run)
    assert len(data['rows'])==2 and {row['after']['source']['article_label'] for row in data['rows']}=={'Услуги проект А','Услуги проект Б'}


def test_budget_source_keeps_human_accepted_snapshot_not_later_unreviewed_capture(linked):
    client,engine,user,state=linked;source=create(client);run=capture(engine,state);data=preview(client,run)
    assert apply(client,source,run,data).status_code==200
    source=client.get(ROOT).json()['items'][0]
    state['parsed']=parsed(operation('130.00'))
    newer=sync(client,engine,state,source)
    assert newer!=run
    with Session(engine) as db:assert service.latest_valid_plan(db,user)['id']==run


def test_reviewed_change_preserves_existing_vat_and_payment_links(linked):
    from apps.api.domains.cash_ledger import Operation,Edit
    client,engine,user,state=linked;source=create(client);run=capture(engine,state);data=preview(client,run)
    assert apply(client,source,run,data).status_code==200
    source=client.get(ROOT).json()['items'][0]
    with Session(engine) as db:
        target=db.scalar(select(OpexEntry))
        planned=cash.write(db,user,Operation(paid_on='2026-11-20',period='2026-11-01',amount='50',account='manual',
            direction='out',kind='opex',category_code='services',planned=True))
        body=Edit(**review.existing_operation(target),version=target.version,vat='20',links={'planned_entry_id':planned.id})
        cash.write(db,user,body,identity=target.id);db.commit();identity=target.id;planned_id=planned.id
    state['parsed']=parsed(operation('130'))
    run=sync(client,engine,state,source);data=preview(client,run);row=next(row for row in data['rows'] if row['target_id']==identity)
    body={'source_version':source['version'],'preview_hash':data['preview_hash'],'selected_rows':[row['id']],'activate':False,'request_key':str(uuid4())}
    response=client.post(RUNS+'/'+run+'/apply',json=body);assert response.status_code==200,response.text
    with Session(engine) as db:
        target=db.get(OpexEntry,identity);assert target.amount==130 and target.vat==20 and target.links=={'planned_entry_id':planned_id}
    state['parsed']=parsed(operation('10'))
    run=sync(client,engine,state,source);row=next(row for row in preview(client,run)['rows'] if row['target_id']==identity)
    assert row['reason']=='vat_exceeds_source_amount' and not row['can_apply']


def test_historical_balance_warning_does_not_freeze_new_rows_on_same_account(linked):
    client,engine,_user,state=linked
    state['parsed']=parsed(operation())
    state['parsed']['balances']=[{'account':'t-bank','sheet':'затраты факт','line':2,'difference':'0.01'}]
    source=create(client);run=capture(engine,state);data=preview(client,run)
    assert data['rows'][0]['selected_default'] and data['balances'][0]['difference']=='0.01'
    assert apply(client,source,run,data).status_code==200
    source=client.get(ROOT).json()['items'][0]
    state['parsed']['operations'].append(operation('200',uid='new',line=8,paid_on='2026-10-18'))
    sync(client,engine,state,source)
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(OpexEntry))==2


def test_acknowledging_disappearance_does_not_accept_possible_replacement(linked):
    client,engine,_user,state=linked;state['parsed']=parsed(operation(uid=None))
    source=create(client);run=capture(engine,state);assert apply(client,source,run,preview(client,run)).status_code==200
    source=client.get(ROOT).json()['items'][0]
    state['parsed']=parsed(operation('130',uid=None,line=19))
    run=sync(client,engine,state,source);data=preview(client,run)
    missing=next(row for row in data['rows'] if row['reason']=='missing_from_source')
    response=client.post(RUNS+'/'+run+'/apply',json={'source_version':source['version'],'preview_hash':data['preview_hash'],
        'selected_rows':[missing['id']],'activate':False,'request_key':str(uuid4())})
    assert response.status_code==200,response.text
    again=sync(client,engine,state,source);data=preview(client,again)
    assert any(row['reason']=='initial_review_required' and not row['selected_default'] for row in data['rows'])
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(OpexEntry))==1
        assert db.scalar(select(OpexEntry.amount))==100


def test_allocated_expense_payment_is_non_applicable_in_source_review(linked):
    from apps.api.expense_models import ExpensePaymentAllocation
    client,engine,_user,state=linked;source=create(client);run=capture(engine,state)
    assert apply(client,source,run,preview(client,run)).status_code==200
    source=client.get(ROOT).json()['items'][0]
    with Session(engine) as db:
        entry=db.scalar(select(OpexEntry))
        db.add(ExpensePaymentAllocation(tenant_id='one',request_id='synthetic-expense',cash_entry_id=entry.id,
            cash_version=entry.version,cash_source_hash='a'*64,amount=Decimal('20'),paid_on=entry.day,reason='Synthetic allocation',created_by='owner'))
        db.commit()
    state['parsed']=parsed(operation('130'));run=sync(client,engine,state,source)
    row=preview(client,run)['rows'][0]
    assert row['reason']=='expense_payment_linked' and not row['can_apply']


def test_download_has_total_deadline_even_when_stream_keeps_delivering(tmp_path,monkeypatch):
    from apps.api.services import finance_sources_download as downloader
    clock=[0.0];monkeypatch.setattr(downloader.time,'monotonic',lambda:clock[0])
    class SlowStream(httpx.SyncByteStream):
        def __iter__(self):
            yield b'PK\x03\x04'
            clock[0]=91
            yield b'late'
    with pytest.raises(SourceDownloadError,match='source_timeout'):
        download('abc123456789',tmp_path/'slow.xlsx',transport=httpx.MockTransport(lambda _:httpx.Response(200,stream=SlowStream())))


def test_factual_cutoff_does_not_hide_valid_payment_date_for_unknown_article(linked):
    client,engine,_user,state=linked
    unknown=operation('200',uid='unknown',paid_on='2026-10-21',label='Неизвестный расход')
    unknown.update(kind='unclassified',category_code='')
    state['parsed']=parsed(operation(),unknown)
    source=create(client);data=preview(client,capture(engine,state))
    assert data['summary']['invalid']==1 and data['factual_data_date']=='2026-10-21'


def test_new_future_row_is_not_confirmed_automatically_when_the_clock_advances(linked):
    client,engine,_user,state=linked;source=create(client);run=capture(engine,state)
    assert apply(client,source,run,preview(client,run)).status_code==200
    source=client.get(ROOT).json()['items'][0]
    future=operation('200',uid='future-new',line=7,paid_on='2026-10-16')
    # First observation represents the provider row before its payment date.
    # All stored source values stay the same when only parser as_of advances.
    future['planned']=True;future['issues']=[{'code':'future_payment_needs_confirmation'}]
    state['parsed']=parsed(operation(),future)
    sync(client,engine,state,source)
    future['planned']=False;future['issues']=[]
    state['parsed']=parsed(operation(),future)
    run=sync(client,engine,state,source);data=preview(client,run)
    row=next(row for row in data['rows'] if row['after']['amount']=='200.00')
    assert row['reason']=='initial_review_required' and not row['selected_default']
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(OpexEntry))==1


def _fail_once(engine, code):
    with Session(engine) as db:
        due = db.scalar(select(Job).order_by(Job.created_at.desc())).next_attempt_at
    lease = jobs.claim_job(engine, due)
    assert lease
    jobs.record_failure(engine, lease, code)
    with Session(engine) as db:
        return db.scalar(select(Job).order_by(Job.created_at.desc()))


def test_transient_failure_retries_every_two_hours_until_the_next_daily_run(linked):
    client,engine,_user,_state=linked;source=create(client)
    with Session(engine) as db:
        db.get(Source,source['id']).next_run_at=jobs.now()+timedelta(hours=20);db.commit()
    response=client.post(ROOT+'/'+source['id']+'/sync',json={'version':source['version'],'request_key':str(uuid4())})
    assert response.status_code==202,response.text
    for attempt in range(1,5):
        job=_fail_once(engine,'source_network_error')
        assert job.state=='retry' and service.utc(job.next_attempt_at)<=jobs.now()+timedelta(hours=1),attempt
    for attempt in range(5,8):
        job=_fail_once(engine,'source_network_error')
        wait=service.utc(job.next_attempt_at)-jobs.now()
        assert job.state=='retry' and timedelta(minutes=119)<=wait<=timedelta(minutes=121),(attempt,wait)
    with Session(engine) as db:
        db.get(Source,source['id']).next_run_at=jobs.now()+timedelta(hours=1);db.commit()
    job=_fail_once(engine,'source_network_error')
    assert job.state=='failed' and job.error_code=='source_network_error'


def test_permanent_failure_still_stops_at_once(linked):
    client,engine,_user,_state=linked;source=create(client)
    with Session(engine) as db:
        db.get(Source,source['id']).next_run_at=jobs.now()+timedelta(hours=20);db.commit()
    response=client.post(ROOT+'/'+source['id']+'/sync',json={'version':source['version'],'request_key':str(uuid4())})
    assert response.status_code==202,response.text
    assert _fail_once(engine,'source_access_required').state=='failed'
