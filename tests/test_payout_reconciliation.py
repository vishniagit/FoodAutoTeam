from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
from datetime import datetime,timezone
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,update,delete,event,text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Base,Task
from apps.api.calendar_models import BusinessCalendar
from apps.api.task_transition_models import TaskTransitionFact
from apps.api.workspace_models import ImportBatch,SourceSnapshot
from apps.api.payout_reconciliation_models import PayoutBase,ExpectedPayout as Expected,BankReceipt as Receipt,PayoutReconciliationEvent as Event
from apps.api.domains import payout_reconciliation as domain
from apps.api.services import payout_reconciliation as service
from apps.api.domains import paged_lists
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path

ROOT='/payout-reconciliation'


def test_prototype_upgrade_and_populated_downgrade_fail_closed():
    path=Path(__file__).resolve().parents[1]/'scripts/migration_templates/payout_reconciliation.py'
    spec=spec_from_file_location('payout_schema_prototype',path);module=module_from_spec(spec);spec.loader.exec_module(module)
    engine=create_engine('sqlite://')
    with engine.begin() as connection:module.upgrade(connection)
    with engine.begin() as connection:module.downgrade(connection)
    with engine.begin() as connection:module.upgrade(connection)
    with Session(engine) as db:
        service.create(db,{'id':'financial','roles':['finance'],'tenant_id':'one','demo':True},'expected',expected());db.commit()
    with engine.begin() as connection:
        with pytest.raises(RuntimeError,match='prevent downgrade'):module.downgrade(connection)
        assert connection.scalar(text('SELECT COUNT(*) FROM expected_payouts'))==1
    engine.dispose()


def test_native_postgres_exact_cents_parallel_pair_cas_and_sql_guards():
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('Owned native PostgreSQL test session is not configured')
    schema='payout_prep_'+uuid4().hex
    admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text('CREATE SCHEMA '+schema))
    engine=create_engine(url,connect_args={'options':'-csearch_path='+schema})
    user={'id':'native-finance','tenant_id':'one','roles':['finance'],'demo':True}
    try:
        PayoutBase.metadata.create_all(engine,tables=[Expected.__table__,Receipt.__table__,Event.__table__])
        with Session(engine) as db:
            exp,_=service.create(db,user,'expected',expected(amount='9999999999999999.99',expected_on=datetime.now(timezone.utc).date().isoformat()))
            rec,_=service.create(db,user,'receipt',receipt(amount='9999999999999999.99',received_on=datetime.now(timezone.utc).date().isoformat()))
            db.commit();assert exp.amount_minor==999999999999999999
            body={'expected_id':exp.id,'expected_version':1,'receipt_id':rec.id,'receipt_version':1,'date_window_days':30,'tolerance':'0.00'}
            frozen=service.preview(db,user,body)
            payload={**body,'preview_hash':frozen['preview_hash'],'action':'allocate','allocation':'1.00',
                'accept_shortfall':False,'source_note':'Native concurrent manual allocation','idempotency_key':str(uuid4())}
        barrier=Barrier(2)
        def write(key):
            with Session(engine) as db:
                barrier.wait()
                try:
                    fact,_=service.record(db,user,{**payload,'idempotency_key':key});db.commit();return fact.id
                except Exception as error:
                    db.rollback();return getattr(error,'status_code',type(error).__name__)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(write,[str(uuid4()),str(uuid4())]))
        assert sum(isinstance(value,str) and len(value)==36 for value in results)==1
        assert 409 in results
        with Session(engine) as db:
            assert db.scalar(select(Expected.allocated_minor))==100
            fact=db.scalar(select(Event));assert fact.allocation_minor==100
            identity=fact.id
        for statement in (update(Expected).values(reference='changed'),delete(Receipt),update(Event).where(Event.id==identity).values(action='exception')):
            with engine.connect() as conn:
                with pytest.raises(DatabaseError):conn.execute(statement)
                conn.rollback()
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text('DROP SCHEMA '+schema+' CASCADE'))
        admin.dispose()


def candidate_query(client,exp,**changes):
    return client.get(ROOT+'/expected/'+exp['id']+'/candidates',params={
        'expected_version':exp['version'],'source_hash':exp['source_hash'],**changes})


def test_candidates_exact_scope_reference_dates_and_ambiguity_without_writes(fixture):
    engine,client,user=fixture
    exp=register(client,'expected',expected(reference='literal%_REF',account='Account%_'))
    first=register(client,'receipts',receipt(reference='literal%_REF',account='Account%_'))
    assert candidate_query(client,exp).json()['candidate_state']=='unique'
    second=register(client,'receipts',receipt(reference='literal%_REF',account='Account%_'))
    for changes in ({'reference':'literalXXREF'},{'account':'AccountXX'},{'channel':'Ozon'},
                    {'received_on':'2026-10-05'},{'amount':'99.00'},{'channel':None,'account':None}):
        register(client,'receipts',receipt(**{'reference':'literal%_REF','account':'Account%_',**changes}))
    user['tenant_id']='foreign'
    register(client,'receipts',receipt(reference='literal%_REF',account='Account%_'))
    user['tenant_id']='one'
    sql=[]
    def watch(_c,_u,s,_p,_ctx,_many):sql.append(s)
    event.listen(engine,'before_cursor_execute',watch)
    result=candidate_query(client,exp).json()
    event.remove(engine,'before_cursor_execute',watch)
    assert result['candidate_state']=='ambiguous' and result['candidate_count']==2
    assert {row['id'] for row in result['items']}=={first['id'],second['id']}
    assert result['requires_exact_pair_preview'] and not result['automatic_selection']
    assert not result['bank_verified'] and not result['bank_coverage_known']
    assert all(row['remaining_difference']=='0.00' and row['reference_match']=='exact_literal' for row in result['items'])
    assert all('source_note' not in row for row in result['items'])
    assert not any(statement.startswith(('INSERT','UPDATE','DELETE')) for statement in sql)
    assert candidate_query(client,exp,tolerance='1.00',date_window_days=1).json()['candidate_count']==4
    assert candidate_query(client,exp,expected_version=2).status_code==409
    assert candidate_query(client,exp,source_hash='0'*64).status_code==409
    assert candidate_query(client,exp,date_window_days=31).status_code==422
    assert candidate_query(client,exp,tolerance='NaN').status_code==422
    user['roles']=['viewer'];assert candidate_query(client,exp).status_code==403


def test_candidates_use_partial_remainders_and_exclude_exhausted_receipts(fixture):
    _,client,_=fixture
    body=pair(client)
    assert client.post(ROOT+'/records',json=record_body(client,body,allocation='40.00')).status_code==201
    exp=client.get(ROOT+'/expected/'+body['expected_id']).json()
    result=candidate_query(client,exp).json()
    assert result['candidate_state']=='unique' and result['items'][0]['remaining']=='60.00'
    current_receipt=client.get(ROOT+'/receipts/'+body['receipt_id']).json()
    body.update(expected_version=exp['version'],receipt_version=current_receipt['version'])
    assert client.post(ROOT+'/records',json=record_body(client,body,allocation='60.00')).status_code==201
    exp=client.get(ROOT+'/expected/'+body['expected_id']).json()
    assert candidate_query(client,exp).json()['candidate_state']=='none'
    new_expected=register(client,'expected',expected())
    assert candidate_query(client,new_expected).json()['candidate_count']==0


def test_candidate_pages_bind_source_and_declared_matching_parameters(fixture):
    _,client,user=fixture;exp=register(client,'expected',expected())
    for _ in range(27):register(client,'receipts',receipt())
    first=candidate_query(client,exp).json()
    assert len(first['items'])==25 and first['candidate_count']==27 and first['has_more']
    last=candidate_query(client,exp,cursor=first['next_cursor']).json()
    assert len(last['items'])==2 and not last['has_more']
    assert candidate_query(client,exp,cursor=first['next_cursor'],tolerance='1.00').status_code==422
    user['id']='other-finance';assert candidate_query(client,exp,cursor=first['next_cursor']).status_code==422


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.setattr(service,'now',lambda:datetime(2026,10,6,12,tzinfo=timezone.utc))
    monkeypatch.setattr(paged_lists,'now',service.now)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine,tables=[ImportBatch.__table__,SourceSnapshot.__table__,Task.__table__, TaskDependency.__table__, TaskMention.__table__, TaskTelegramDelivery.__table__,BusinessCalendar.__table__,TaskTransitionFact.__table__,Expected.__table__,Receipt.__table__,Event.__table__])
    user={'id':'financial-subject','tenant_id':'one','roles':['finance'],'demo':True}
    app=FastAPI();app.state.engine=engine;app.include_router(domain.router);app.dependency_overrides[security.actor]=lambda:user
    with TestClient(app) as client:yield engine,client,user
    engine.dispose()


def expected(**changes):
    return {'amount':'100.00','reference':'payment-001','source_ref':'Manual payout document','source_transaction_id':str(uuid4()),
        'source_note':'Explicit manual expected payout','idempotency_key':str(uuid4()),'channel':'WB','account':'manual account','expected_on':'2026-10-06',**changes}


def receipt(**changes):
    return {'amount':'100.00','reference':'payment-001','source_ref':'Manual bank document','source_transaction_id':str(uuid4()),
        'source_note':'Explicit manual bank receipt','idempotency_key':str(uuid4()),'channel':'WB','account':'manual account','bank_account_label':'manual bank account','received_on':'2026-10-06',**changes}


def register(client,kind,body):
    response=client.post(ROOT+'/'+kind,json=body);assert response.status_code==201,response.text;return response.json()


def pair(client,expected_body=None,receipt_body=None,**policy):
    exp=register(client,'expected',expected_body or expected());rec=register(client,'receipts',receipt_body or receipt())
    return {'expected_id':exp['id'],'expected_version':exp['version'],'receipt_id':rec['id'],'receipt_version':rec['version'],'date_window_days':0,'tolerance':'0.00',**policy}


def record_body(client,pair,**changes):
    preview=client.post(ROOT+'/preview',json=pair);assert preview.status_code==200,preview.text
    return {**pair,'preview_hash':preview.json()['preview_hash'],'action':'allocate','allocation':'100.00','accept_shortfall':False,
        'source_note':'Explicit reconciliation decision','idempotency_key':str(uuid4()),**changes}


def test_prep_isolated_and_readonly_preview_leaves_all_sources_unchanged(fixture):
    engine,client,_=fixture;body=pair(client);before=client.get(ROOT+'/expected/'+body['expected_id']).json();sql=[]
    def watch(_c,_u,s,_p,_ctx,_many):sql.append(s)
    event.listen(engine,'before_cursor_execute',watch);preview=client.post(ROOT+'/preview',json=body);event.remove(engine,'before_cursor_execute',watch)
    assert preview.status_code==200 and preview.json()['can_allocate'] and not preview.json()['bank_coverage_known']
    assert preview.headers['cache-control']=='no-store' and not any(statement.startswith(('INSERT','UPDATE','DELETE')) for statement in sql)
    assert client.get(ROOT+'/expected/'+body['expected_id']).json()==before
    assert PayoutBase is Base
    with Session(engine) as db:assert db.scalar(select(Event.id)) is None


def test_actual_exception_task_created_fact_and_uuid_replay_are_one_transaction(fixture):
    engine,client,_=fixture;body=pair(client,receipt_body=receipt(amount='99.00'))
    payload=record_body(client,body,action='exception',allocation='0.00')
    first=client.post(ROOT+'/records',json=payload);assert first.status_code==201
    replay=client.post(ROOT+'/records',json=payload);assert replay.status_code==201 and replay.json()['unchanged']
    with Session(engine) as db:
        evidence=db.get(Event,first.json()['id']);task=db.get(Task,evidence.snapshot['task_id'])
        assert evidence.snapshot['task_created'] and task.role=='finance' and task.object_ref==evidence.id
        assert task.source=='finance_payout_mismatch' and '99' not in task.title
        facts=db.scalars(select(TaskTransitionFact).where(TaskTransitionFact.task_id==task.id)).all()
        assert len(facts)==1 and facts[0].kind=='created' and facts[0].task_role=='finance'
        assert len(db.scalars(select(Task)).all())==1
        assert db.get(Expected,body['expected_id']).allocated_minor==0


def test_exception_downstream_failure_rolls_back_both_sources_task_and_fact(fixture,monkeypatch):
    engine,client,_=fixture;body=pair(client);payload=record_body(client,body,action='exception',allocation='0.00')
    original=service.prepare_exception_task
    def fail(*args,**kwargs):original(*args,**kwargs);raise RuntimeError('Injected downstream failure')
    monkeypatch.setattr(service,'prepare_exception_task',fail)
    with pytest.raises(RuntimeError):client.post(ROOT+'/records',json=payload)
    with Session(engine) as db:
        assert db.get(Expected,body['expected_id']).reconciliation_version==1
        assert db.get(Receipt,body['receipt_id']).reconciliation_version==1
        assert db.scalar(select(Task.id)) is None and db.scalar(select(TaskTransitionFact.id)) is None and db.scalar(select(Event.id)) is None


@pytest.mark.parametrize('corruption',['oversized','bad_hash'])
def test_legacy_corrupt_original_cannot_claim_successful_uuid_replay(fixture,corruption):
    engine,client,_=fixture;body=pair(client);payload=record_body(client,body)
    saved=client.post(ROOT+'/records',json=payload).json()
    # Isolated malformed-legacy fixture, not a production guard relaxation.
    with engine.begin() as conn:
        conn.execute(text('DROP TRIGGER payout_reconciliation_no_update'))
        values={'snapshot':{'legacy':'x'*17000}} if corruption=='oversized' else {'snapshot_hash':'0'*64}
        conn.execute(update(Event).where(Event.id==saved['id']).values(**values))
    replay=client.post(ROOT+'/records',json=payload)
    assert replay.status_code==409
    with Session(engine) as db:
        assert db.get(Expected,body['expected_id']).reconciliation_version==2
        assert db.get(Receipt,body['receipt_id']).reconciliation_version==2
        assert len(db.scalars(select(Event.id)).all())==1


def test_exact_settlement_immutable_receipt_and_uuid_replay(fixture):
    engine,client,_=fixture;body=pair(client);record=record_body(client,body)
    first=client.post(ROOT+'/records',json=record);assert first.status_code==201,first.text
    replay=client.post(ROOT+'/records',json=record).json();assert replay['unchanged'] and replay['id']==first.json()['id']
    assert client.post(ROOT+'/records',json={**record,'source_note':'Other reason'}).status_code==409
    assert client.get(ROOT+'/expected/'+body['expected_id']).json()['state']=='matched'
    detail=client.get(ROOT+'/records/'+first.json()['id']).json()
    assert detail['integrity']=='verified' and detail['snapshot']['expected_after']['remaining']=='0.00'
    assert not detail['snapshot']['task_created'] and 'actor_hash' not in detail
    with Session(engine) as db:assert len(db.scalars(select(Event.id)).all())==1


def test_partial_payments_and_two_expected_payouts_share_receipt_without_double_spend(fixture):
    _,client,_=fixture;body=pair(client,receipt_body=receipt(amount='150.00'))
    first=record_body(client,body,allocation='40.00');assert client.post(ROOT+'/records',json=first).status_code==201
    current=client.get(ROOT+'/expected/'+body['expected_id']).json();bank=client.get(ROOT+'/receipts/'+body['receipt_id']).json()
    assert current['state']=='partial' and current['remaining']=='60.00' and bank['remaining']=='110.00'
    assert client.post(ROOT+'/records',json=record_body(client,{**body,'expected_version':2,'receipt_version':2},allocation='110.00')).status_code==422
    remaining=record_body(client,{**body,'expected_version':2,'receipt_version':2},allocation='60.00');assert client.post(ROOT+'/records',json=remaining).status_code==201
    second=register(client,'expected',expected(amount='50.00'))
    second_pair={**body,'expected_id':second['id'],'expected_version':1,'receipt_version':3}
    assert client.post(ROOT+'/records',json=record_body(client,second_pair,allocation='50.00')).status_code==201
    assert client.get(ROOT+'/receipts/'+body['receipt_id']).json()['allocated']=='150.00'
    assert client.post(ROOT+'/records',json=first).json()['unchanged']


def test_tolerance_is_explicit_shortfall_not_created_money(fixture):
    _,client,_=fixture;body=pair(client,receipt_body=receipt(amount='99.00'),tolerance='1.00')
    saved=client.post(ROOT+'/records',json=record_body(client,body,allocation='99.00',accept_shortfall=True));assert saved.status_code==201,saved.text
    value=client.get(ROOT+'/expected/'+body['expected_id']).json()
    assert value['state']=='shortfall_within_tolerance' and value['allocated']=='99.00' and value['remaining']==value['accepted_shortfall']=='1.00'
    assert client.get(ROOT+'/receipts/'+body['receipt_id']).json()['remaining']=='0.00'
    other=pair(client,receipt_body=receipt(amount='99.00'))
    assert client.post(ROOT+'/records',json=record_body(client,other,allocation='99.00',accept_shortfall=True)).status_code==422


@pytest.mark.parametrize('change,blocker',[
    ({'account':'another account'},'manual_account_scope_mismatch'),
    ({'channel':'Ozon'},'manual_account_scope_mismatch'),
    ({'reference':'different-reference'},'payment_reference_mismatch'),
    ({'received_on':'2026-10-05'},'date_outside_declared_window'),
    ({'channel':None,'account':None},'receipt_scope_unclassified')])
def test_mismatches_are_explicit_blocked_and_exception_does_not_allocate(fixture,change,blocker):
    _,client,_=fixture;body=pair(client,receipt_body=receipt(amount='1100.00',**change))
    preview=client.post(ROOT+'/preview',json=body).json();assert blocker in preview['blockers'] and preview['remaining_difference']=='1000.00'
    record=record_body(client,body);assert client.post(ROOT+'/records',json=record).status_code==422
    exception=client.post(ROOT+'/records',json={**record,'action':'exception','allocation':'0.00'});assert exception.status_code==201,exception.text
    assert client.get(ROOT+'/expected/'+body['expected_id']).json()['state']=='mismatch'
    assert client.get(ROOT+'/receipts/'+body['receipt_id']).json()['allocated']=='0.00'
    assert client.get(ROOT+'/records/'+exception.json()['id']).json()['snapshot']['preview']['remaining_difference']=='1000.00'


def test_reference_is_literal_and_date_window_does_not_change_amount(fixture):
    _,client,_=fixture;body=pair(client,expected_body=expected(reference='100%_payment'),receipt_body=receipt(reference='100%_payment',received_on='2026-10-05'),date_window_days=1)
    assert client.post(ROOT+'/preview',json=body).json()['can_allocate']
    assert len(client.get(ROOT+'/expected',params={'q':'%_'}).json()['items'])==1


@pytest.mark.parametrize('changes',[{'amount':100.00},{'amount':'NaN'},{'amount':'Infinity'},{'amount':'1.001'},{'amount':'-1.00'},
    {'amount':'1e9999'},{'amount':'0.00'},{'currency':'USD'},{'idempotency_key':'wrong'},{'received_on':'2026-10-07'},
    {'received_on':'1999-01-01'},{'account':' trailing '},{'channel':None},{'source_note':'  '},{'extra':'wrong'}])
def test_invalid_receipt_contract_never_creates_money(fixture,changes):
    engine,client,_=fixture;assert client.post(ROOT+'/receipts',json=receipt(**changes)).status_code==422
    with Session(engine) as db:assert db.scalar(select(Receipt.id)) is None


def test_exact_large_cents_and_duplicate_source_transaction_not_document(fixture):
    _,client,_=fixture;body=expected(amount='9999999999999999.99',source_ref='Same report',source_transaction_id='row-1')
    first=register(client,'expected',body);assert first['amount']=='9999999999999999.99'
    assert client.post(ROOT+'/expected',json=body).json()['unchanged']
    assert client.post(ROOT+'/expected',json={**body,'idempotency_key':str(uuid4())}).status_code==409
    assert client.post(ROOT+'/expected',json={**body,'source_transaction_id':'row-2','idempotency_key':str(uuid4())}).status_code==201


def test_tenant_and_finance_rights_no_identifier_enumeration(fixture):
    _,client,user=fixture;body=pair(client);user['tenant_id']='other'
    assert client.get(ROOT+'/expected/'+body['expected_id']).status_code==404 and client.post(ROOT+'/preview',json=body).status_code==404
    user['tenant_id']='one';user['roles']=['viewer']
    assert client.get(ROOT+'/expected').status_code==403 and client.post(ROOT+'/records',json={}).status_code==403


def test_stale_pair_hash_and_transaction_rollback_preserve_source_versions(fixture):
    engine,client,user=fixture;body=pair(client);record=record_body(client,body)
    assert client.post(ROOT+'/records',json={**record,'preview_hash':'f'*64}).status_code==409
    with Session(engine) as db:service.record(db,user,record);db.rollback()
    assert client.get(ROOT+'/expected/'+body['expected_id']).json()['version']==1
    assert client.post(ROOT+'/records',json=record).status_code==201
    assert client.post(ROOT+'/records',json={**record,'idempotency_key':str(uuid4())}).status_code==409


def test_sql_immutability_sources_and_journal(fixture):
    engine,client,_=fixture;body=pair(client);assert client.post(ROOT+'/records',json=record_body(client,body)).status_code==201
    for statement in (update(Expected).values(reference='Other reference'),delete(Expected),delete(Receipt),update(Event).values(action='exception'),delete(Event),update(Receipt).values(allocated_minor=0,reconciliation_version=3)):
        with pytest.raises(DatabaseError):
            with engine.begin() as conn:conn.execute(statement)


def test_import_revision_association_is_not_report_derived_payout_and_stale_blocks(fixture):
    engine,client,_=fixture
    with Session(engine) as db:
        db.add(ImportBatch(id='batch',tenant_id='one',stream='finance:WB:manual account',source_key='report',payload_hash='a'*64,payload={'PRIVATE_RAW':True},row_count=1,revision=1))
        db.add(SourceSnapshot(id='snapshot',tenant_id='one',batch_id='batch',payload_hash='a'*64,payload={'PRIVATE_RAW':True},revision=1));db.commit()
    linked=expected(amount='999.00',import_association={'batch_id':'batch','revision':1,'payload_hash':'a'*64})
    body=pair(client,expected_body=linked,receipt_body=receipt(amount='999.00'))
    value=client.get(ROOT+'/expected/'+body['expected_id']);assert 'PRIVATE_RAW' not in value.text and value.json()['amount']=='999.00'
    with Session(engine) as db:
        batch=db.get(ImportBatch,'batch');batch.revision=2;batch.payload_hash='b'*64;db.commit()
    preview=client.post(ROOT+'/preview',json=body).json();assert not preview['linked_report_current'] and 'linked_report_revision_changed' in preview['blockers']
    assert client.post(ROOT+'/records',json=record_body(client,body,allocation='999.00')).status_code==422
    assert client.post(ROOT+'/expected',json=expected(import_association={'batch_id':'batch','revision':1,'payload_hash':'a'*64})).status_code==409


def test_bounded_pages_cursor_scope_and_report_not_filtered_bank_coverage(fixture):
    engine,client,user=fixture
    for i in range(27):register(client,'expected',expected(reference=f'payment-{i}'))
    first=client.get(ROOT+'/expected').json();assert len(first['items'])==25 and first['has_more']
    second=client.get(ROOT+'/expected',params={'cursor':first['next_cursor']}).json();assert len(second['items'])==2
    assert client.get(ROOT+'/expected',params={'cursor':first['next_cursor'],'q':'changed'}).status_code==422
    user['id']='other';assert client.get(ROOT+'/expected',params={'cursor':first['next_cursor']}).status_code==422
    report=client.get(ROOT+'/report').json();assert report['counts']['expected']==[{'state':'unmatched','count':27}]
    assert report['totals']['expected']['remaining']=='2700.00' and not report['bank_coverage_known']
