"""Synthetic manual dialogue evidence, never external communication."""
from datetime import datetime,timedelta,timezone
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine,select,func,event,MetaData
from sqlalchemy.orm import Session
from apps.api.models import Base,SKU,Task,Audit,now
from apps.api.calendar_models import BusinessCalendar
from apps.api.buyer_conversation_models import ConversationBase,BuyerThread,BuyerMessage,BuyerThreadEvent
from apps.api.services import buyer_conversations as service
from apps.api.domains import buyer_conversations as domain
from apps.api.security import actor
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError
from scripts.migration_templates import buyer_conversations as ddl
import os
from sqlalchemy.exc import OperationalError

USER={'id':'synthetic-author','tenant_id':'one','roles':['marketplace_manager']}


@pytest.fixture
def engine(tmp_path):
    result=create_engine('sqlite:///'+str(tmp_path/'conversations.db'))
    Base.metadata.create_all(result);ConversationBase.metadata.create_all(result)
    with Session(result) as db:
        db.add_all([SKU(id='sku-one',tenant_id='one',code='ONE',name='Synthetic SKU',category='Synthetic',price=100,cost=50,stock=0),SKU(id='sku-two',tenant_id='two',code='TWO',name='Foreign SKU',category='Synthetic',price=100,cost=50,stock=0)]);db.commit()
    yield result
    result.dispose()


def body(**changes):
    return service.Create(channel='WB',kind='question',sku_id='sku-one',source_id='question-1',source_ref='Synthetic local source',received_at=now()-timedelta(days=2),text='Synthetic product question',idempotency_key=uuid4(),**changes)


def action(version=1,action='draft_saved',**changes):
    values={'version':version,'action':action,'idempotency_key':uuid4(),**changes}
    if action=='draft_saved':values.setdefault('draft','Synthetic manual draft')
    if action in ('closed','reopened','escalated'):values.setdefault('reason','Synthetic administrative reason')
    return service.Action(**values)


def test_unknown_sla_draft_and_internal_reply_never_claim_delivery(engine):
    with Session(engine) as db:
        result=service.create(db,USER,body());db.commit()
        row=db.get(BuyerThread,result['id']);assert row.sla is None and row.due_at is None and row.first_reply_at is None
        draft=service.act(db,USER,row.id,action());db.commit()
        assert draft['status']=='draft' and not draft['externally_sent']
        reply=service.act(db,USER,row.id,action(2,'reply_recorded',text='Synthetic answer',source_id='reply-1',source_ref='Manual internal reply',occurred_at=now()-timedelta(days=1)));db.commit()
        assert reply['status']=='internally_recorded' and not reply['snapshot']['externally_sent']
        assert db.scalar(select(func.count()).select_from(BuyerMessage))==2


def test_scrub_before_hash_storage_history_and_audit(engine):
    with Session(engine) as db:
        initial=body().model_copy(update={'text':'Question from test@example.com +7 (999) 123-45-67'})
        initial=service.Create.model_validate(initial.model_dump())
        result=service.create(db,USER,initial);db.commit()
        service.act(db,USER,result['id'],action(draft='Reply test@example.com +7 (999) 123-45-67'));db.commit()
        for model in (BuyerMessage,BuyerThreadEvent,Audit):
            for row in db.scalars(select(model)):
                payload=str(row.__dict__)
                assert 'test@example.com' not in payload and '+7 (999) 123-45-67' not in payload
        assert '[EMAIL]' in db.scalar(select(BuyerMessage.text))


def test_exact_uuid_replay_does_not_revert_current_status(engine):
    with Session(engine) as db:
        initial=body();result=service.create(db,USER,initial);db.commit()
        operation=action();service.act(db,USER,result['id'],operation);db.commit()
        replay=service.create(db,USER,initial)
        assert replay['unchanged'] and replay['evidence_version']==1 and replay['version']==2
        assert service.act(db,USER,result['id'],operation)['unchanged']
        with pytest.raises(HTTPException) as error:service.act(db,USER,result['id'],operation.model_copy(update={'draft':'Changed manual content'}))
        assert error.value.status_code==409
        db.rollback()
        with pytest.raises(HTTPException):service.create(db,USER,initial.model_copy(update={'text':'Changed question'}))


def test_identity_dedup_is_not_changed_body_success(engine):
    with Session(engine) as db:
        result=service.create(db,USER,body());db.commit()
        with pytest.raises(HTTPException) as error:service.create(db,USER,body())
        assert error.value.status_code==409
        db.rollback();assert db.get(BuyerThread,result['id']).version==1


def test_safety_sticky_and_tasks_deduplicated_without_buyer_text(engine):
    with Session(engine) as db:
        initial=body().model_copy(update={'text':'Плесень, отравился test@example.com'})
        result=service.create(db,USER,service.Create.model_validate(initial.model_dump()));db.commit()
        assert result['status']=='escalated'
        service.act(db,USER,result['id'],action());db.commit()
        assert db.get(BuyerThread,result['id']).status=='escalated'
        service.act(db,USER,result['id'],action(2,'closed'));db.commit()
        service.act(db,USER,result['id'],action(3,'reopened'));db.commit()
        tasks=list(db.scalars(select(Task)))
        assert len(tasks)==2 and {task.role for task in tasks}=={'buyer','product_manager'}
        assert all('Плесень' not in task.title and 'example.com' not in task.title for task in tasks)


@pytest.mark.parametrize('role',['finance','designer','analyst','logistician'])
def test_forbidden_reader_has_no_sql(engine,role):
    queries=[]
    def observe(*args):queries.append(args[2])
    event.listen(engine,'before_cursor_execute',observe)
    try:
        with Session(engine) as db:
            with pytest.raises(HTTPException) as error:service.owned(db,{**USER,'roles':[role]},'anything')
            assert error.value.status_code==403 and queries==[]
    finally:event.remove(engine,'before_cursor_execute',observe)


def test_viewer_readonly_foreign_tenant_and_foreign_sku(engine):
    with Session(engine) as db:
        result=service.create(db,USER,body());db.commit()
        assert service.owned(db,{**USER,'roles':['viewer']},result['id']).id==result['id']
        with pytest.raises(HTTPException) as error:service.act(db,{**USER,'roles':['viewer']},result['id'],action())
        assert error.value.status_code==403
        with pytest.raises(HTTPException) as error:service.owned(db,{**USER,'tenant_id':'two'},result['id'])
        assert error.value.status_code==404
        with pytest.raises(HTTPException) as error:service.create(db,USER,body().model_copy(update={'sku_id':'sku-two','source_id':'other'}))
        assert error.value.status_code==404


def test_stale_cas_and_audit_failure_roll_back_all_evidence(engine,monkeypatch):
    with Session(engine) as db:
        result=service.create(db,USER,body());db.commit()
        service.act(db,USER,result['id'],action());db.commit()
        with pytest.raises(HTTPException):service.act(db,USER,result['id'],action())
        db.rollback()
        def fail(*_):raise RuntimeError('synthetic audit failure')
        monkeypatch.setattr(service,'log',fail)
        with pytest.raises(RuntimeError):service.act(db,USER,result['id'],action(2,'reply_recorded',text='Manual reply',source_id='reply-1',source_ref='Manual source',occurred_at=now()))
        db.rollback()
        assert db.get(BuyerThread,result['id']).version==2
        assert db.scalar(select(func.count()).select_from(BuyerMessage))==1
        assert db.scalar(select(func.count()).select_from(BuyerThreadEvent))==2


def test_explicit_elapsed_sla_frozen_and_closed_is_not_response(engine):
    with Session(engine) as db:
        initial=body(sla={'basis':'elapsed','minutes':60,'source_ref':'Declared local SLA'})
        result=service.create(db,USER,initial);db.commit()
        service.act(db,USER,result['id'],action(action='closed'));db.commit()
        row=db.get(BuyerThread,result['id'])
        assert service.utc(row.due_at)==initial.received_at+timedelta(hours=1) and row.first_reply_at is None


def test_explicit_company_calendar_holiday_and_hash_stale(engine,monkeypatch):
    fixed=datetime(2026,10,9,18,tzinfo=timezone.utc)
    monkeypatch.setattr(service,'now',lambda:fixed)
    with Session(engine) as db:
        db.add(BusinessCalendar(tenant_id='one',timezone='Europe/Moscow',workweek=[0,1,2,3,4],start_minute=540,end_minute=1080,overrides=[{'date':'2026-10-05','working':False,'reason':'Manual company holiday'}],version=3));db.commit()
        captured=service.calendar(db,'one')
        initial=body().model_copy(update={'received_at':datetime(2026,10,2,14,30,tzinfo=timezone.utc),'sla':service.SLA(basis='business_calendar',minutes=60,source_ref='Declared company SLA',calendar_version=3,calendar_hash=captured['hash'])})
        result=service.create(db,USER,initial);db.commit()
        assert service.utc(db.get(BuyerThread,result['id']).due_at)==datetime(2026,10,6,6,30,tzinfo=timezone.utc)
        saved=db.scalar(select(BusinessCalendar));saved.version=4;db.commit()
        assert service.utc(db.get(BuyerThread,result['id']).due_at)==datetime(2026,10,6,6,30,tzinfo=timezone.utc)
        with pytest.raises(HTTPException) as error:service.create(db,USER,initial.model_copy(update={'source_id':'new-question','idempotency_key':uuid4()}))
        assert error.value.status_code==409


@pytest.mark.parametrize('changes',[{'received_at':datetime(2026,1,1)},{'received_at':now()+timedelta(days=1)},{'source_id':'test@example.com'},{'source_ref':'https://example.com/profile'},{'text':' '},{'sla':{'basis':'business_calendar','minutes':60,'source_ref':'Manual source'}},{'sla':{'basis':'elapsed','minutes':True,'source_ref':'Manual source'}}])
def test_invalid_manual_sources_not_facts(changes):
    with pytest.raises(ValueError):service.Create.model_validate({**body().model_dump(),**changes})


def test_orm_append_only_and_capped_replay_fail_closed(engine):
    with Session(engine) as db:
        initial=body();result=service.create(db,USER,initial);db.commit()
        msg=db.scalar(select(BuyerMessage));msg.text='Changed'
        with pytest.raises(ValueError):db.commit()
        db.rollback()


def test_http_metadata_pages_exact_restricted_and_cursor_binding(engine):
    user={**USER};app=FastAPI();app.state.engine=engine;app.include_router(domain.router);app.dependency_overrides[actor]=lambda:user
    with TestClient(app) as client:
        payload=body().model_dump(mode='json')
        result=client.post('/buyer-conversations',json=payload)
        assert result.status_code==201,result.text
        identity=result.json()['id']
        for number in (1,2):
            payload={**body().model_dump(mode='json'),'source_id':'question-'+str(number+1)}
            assert client.post('/buyer-conversations',json=payload).status_code==201
        first=client.get('/buyer-conversations/page?limit=1')
        assert first.status_code==200 and first.headers['cache-control']=='no-store'
        assert len(first.json()['items'])==1 and first.json()['has_more']
        assert 'text' not in first.json()['items'][0] and 'sla' not in first.json()['items'][0]
        assert client.get('/buyer-conversations/page',params={'limit':1,'cursor':first.json()['next_cursor']}).json()['items'][0]['id']!=first.json()['items'][0]['id']
        assert client.get('/buyer-conversations/page',params={'channel':'Ozon','cursor':first.json()['next_cursor']}).status_code==422
        assert client.get('/buyer-conversations/summary').json()['sla_unknown']==3
        exact=client.get('/buyer-conversations/'+identity).json()
        assert exact['overdue'] is None and exact['sla_missing_reason']=='company_sla_not_declared'
        message_id=client.get('/buyer-conversations/'+identity+'/messages-page').json()['items'][0]['id']
        assert client.get('/buyer-conversations/'+identity+'/messages/'+message_id).json()['text']=='Synthetic product question'
        user['tenant_id']='two'
        assert client.get('/buyer-conversations/'+identity).status_code==404
        assert client.get('/buyer-conversations/'+identity+'/messages/'+message_id).status_code==404
        assert client.get('/buyer-conversations/page').json()['items']==[]


def test_explicit_ddl_only_three_tables_and_populated_downgrade_guard(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'template.db'))
    with engine.begin() as conn:
        ddl.install(conn)
        ddl.remove(conn)
        ddl.install(conn)
        conn.execute(text("INSERT INTO buyer_messages(id,tenant_id,thread_id,direction,source_id,source_ref,text,occurred_at,created_at) VALUES ('message','one','thread','incoming','source','Manual source','Synthetic question','2026-10-06','2026-10-06')"))
    for statement in ("UPDATE buyer_messages SET text='Changed'","DELETE FROM buyer_messages"):
        with pytest.raises(DatabaseError):
            with engine.begin() as conn:conn.execute(text(statement))
    with pytest.raises(RuntimeError):
        with engine.begin() as conn:ddl.remove(conn)
    with engine.connect() as conn:assert conn.scalar(text('SELECT COUNT(*) FROM buyer_messages'))==1
    engine.dispose()


def test_oversized_event_replay_does_not_decode_snapshot(engine):
    from sqlalchemy import update
    with Session(engine) as db:
        initial=body();result=service.create(db,USER,initial);db.commit()
        db.execute(update(BuyerThreadEvent).where(BuyerThreadEvent.thread_id==result['id']).values(snapshot={'large':'x'*70000}),execution_options={'synchronize_session':False});db.commit()
        selected=[]
        def observe(*args):selected.append(args[2])
        event.listen(engine,'before_cursor_execute',observe)
        try:
            with pytest.raises(HTTPException) as error:service.create(db,USER,initial)
            assert error.value.status_code==409
            assert not any(statement.startswith('SELECT buyer_thread_events.id, buyer_thread_events.tenant_id') for statement in selected)
        finally:event.remove(engine,'before_cursor_execute',observe)
        evidence=db.scalar(select(BuyerThreadEvent));evidence.snapshot={'huge':'x'*70000}
        with pytest.raises(ValueError):db.commit()
        db.rollback()


@pytest.fixture
def native():
    raw=os.getenv('TEST_DATABASE_URL')
    if not raw:pytest.skip('TEST_DATABASE_URL not configured')
    schema='buyer_conversation_'+uuid4().hex;admin=create_engine(raw)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    result=create_engine(raw,connect_args={'options':f'-csearch_path={schema}'})
    try:
        with result.begin() as conn:
            for model in (SKU,Audit,BusinessCalendar):model.__table__.create(conn)
            ddl.install(conn)
        with Session(result) as db:
            db.add(SKU(id='sku-one',tenant_id='one',code='ONE',name='Synthetic SKU',category='Synthetic',price=100,cost=50,stock=0));db.commit()
        yield result
    finally:
        result.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def test_native_sql_append_only_and_populated_downgrade(native):
    with Session(native) as db:
        created=service.create(db,USER,body());db.commit()
    for statement in ("UPDATE buyer_messages SET text='Changed'","DELETE FROM buyer_messages","UPDATE buyer_thread_events SET action='Changed'","DELETE FROM buyer_thread_events","DELETE FROM buyer_threads","UPDATE buyer_threads SET source_id='Changed'"):
        with pytest.raises(DatabaseError):
            with native.begin() as conn:conn.execute(text(statement))
    with pytest.raises(RuntimeError):
        with native.begin() as conn:ddl.remove(conn)
    with Session(native) as db:assert service.owned(db,USER,created['id']).version==1


def test_native_calendar_writer_blocked_until_frozen_sla_commit(native):
    with Session(native) as db:
        db.add(BusinessCalendar(tenant_id='one',timezone='UTC',workweek=[0,1,2,3,4],start_minute=0,end_minute=1440,overrides=[],version=1));db.commit()
        selected=service.calendar(db,'one')
    initial=body(sla={'basis':'business_calendar','minutes':60,'source_ref':'Declared company policy','calendar_version':1,'calendar_hash':selected['hash']})
    with Session(native) as recorder:
        result=service.create(recorder,USER,initial)
        with Session(native) as writer:
            writer.execute(text("SET LOCAL lock_timeout='100ms'"))
            with pytest.raises(OperationalError) as error:writer.execute(text('UPDATE business_calendars SET version=2'))
            assert error.value.orig.sqlstate=='55P03';writer.rollback()
        recorder.commit()
    with Session(native) as writer:
        writer.execute(text('UPDATE business_calendars SET version=2'));writer.commit()
        assert service.owned(writer,USER,result['id']).sla['calendar']['version']==1


def test_template_matches_only_independent_metadata_and_indexes(tmp_path):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    engine=create_engine('sqlite:///'+str(tmp_path/'metadata.db'))
    try:
        with engine.begin() as conn:
            ddl.install(conn)
            owned_metadata=MetaData()
            for model in (BuyerThread,BuyerMessage,BuyerThreadEvent):model.__table__.to_metadata(owned_metadata)
            assert compare_metadata(MigrationContext.configure(conn),owned_metadata)==[]
    finally:engine.dispose()


@pytest.mark.parametrize('changes',[{'safety_flag':False},{'draft':'Tampered draft'},{'chain_hash':'0'*64},{'status':'new'}])
def test_current_row_must_match_verified_head_before_read_or_cas(engine,changes):
    from sqlalchemy import update
    with Session(engine) as db:
        initial=body().model_copy(update={'text':'Плесень в продукте'})
        result=service.create(db,USER,initial);db.commit()
        db.execute(update(BuyerThread).where(BuyerThread.id==result['id']).values(**changes),execution_options={'synchronize_session':False});db.commit()
        for operation in (lambda:service.owned(db,USER,result['id']),lambda:service.act(db,USER,result['id'],action())):
            with pytest.raises(HTTPException) as error:operation()
            assert error.value.status_code==409
            db.rollback()
        assert db.scalar(select(BuyerThread.version).where(BuyerThread.id==result['id']))==1
        assert db.scalar(select(func.count()).select_from(BuyerThreadEvent))==1
