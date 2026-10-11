from datetime import date
from decimal import Decimal
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,update,delete,event,text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Base,SKU
from apps.api.workspace_models import FinanceLine,ImportBatch
from apps.api.finance_mapping_models import FinanceMappingBase,FinanceMappingPolicy as Policy,FinanceMappingConfiguration as Configuration,FinanceMappingDecision as Decision
from apps.api.domains import finance_mapping as domain
from apps.api.services import finance_mapping_runtime as service
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

ROOT='/finance-mapping'


def test_native_selected_source_exact_cents_config_cas_and_journal_guards():
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('Owned native PostgreSQL test session is not configured')
    schema='finance_mapping_prep_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text('CREATE SCHEMA '+schema))
    engine=create_engine(url,connect_args={'options':'-csearch_path='+schema})
    user={'id':'financial-native','tenant_id':'one','roles':['finance'],'demo':True}
    try:
        Base.metadata.create_all(engine,tables=[SKU.__table__,ImportBatch.__table__,FinanceLine.__table__]);FinanceMappingBase.metadata.create_all(engine,tables=[Policy.__table__,Configuration.__table__,Decision.__table__])
        with Session(engine) as db:
            db.add(SKU(id='a',tenant_id='one',code='a',name='a',category='registered',stock=0,price=Decimal('1'),cost=Decimal('0')))
            db.add(ImportBatch(id='batch',tenant_id='one',stream='finance:WB:manual%_',source_key='synthetic',payload_hash='c'*64,payload={},revision=1,row_count=2))
            for identity,article,amount in [('gross','gross','9999999999999999.99'),('fee','fee','-0.03')]:
                db.add(FinanceLine(id=identity,tenant_id='one',batch_id='batch',source_id=identity,sku_id='a' if article=='gross' else None,day=date(2026,10,1),channel='WB',account='manual%_',article=article,amount=Decimal(amount),quantity=1))
            evidence,_=service.configure(db,user,configuration());db.commit()
            policy=service.owned_policy(db,user,evidence.policy_id);body=request(service.present_policy(policy))
            preview=service.preview(db,user,body)
            assert preview['result']['totals']['registered']=='9999999999999999.96'
            payload={**body,'source_hash':preview['source_hash'],'preview_hash':preview['preview_hash'],'source_note':'Explicit native selected-source capture','idempotency_key':str(uuid4())}
            decision,_=service.capture(db,user,payload);db.commit();identifier=decision.id
            assert service.capture(db,user,payload)[1]
        barrier=Barrier(2)
        def save(_):
            with Session(engine) as db:
                barrier.wait()
                try:row,_=service.configure(db,user,configuration(version=1));db.commit();return row.policy_version
                except Exception as error:db.rollback();return getattr(error,'status_code',type(error).__name__)
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(save,range(2)))
        assert sorted(results)==[2,409]
        for statement in (update(Configuration).values(snapshot_hash='0'*64),delete(Decision).where(Decision.id==identifier),update(Policy).values(account='other',version=3)):
            with engine.connect() as conn:
                with pytest.raises(DatabaseError):conn.execute(statement)
                conn.rollback()
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text('DROP SCHEMA '+schema+' CASCADE'))
        admin.dispose()


@pytest.fixture
def fixture():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine,tables=[SKU.__table__,FinanceLine.__table__,ImportBatch.__table__]);FinanceMappingBase.metadata.create_all(engine,tables=[Policy.__table__,Configuration.__table__,Decision.__table__])
    user={'id':'financial-user','tenant_id':'one','roles':['finance'],'demo':True}
    app=FastAPI();app.state.engine=engine;app.include_router(domain.router);app.dependency_overrides[security.actor]=lambda:user
    with Session(engine) as db:
        for identity in ('a','b'):db.add(SKU(id=identity,tenant_id='one',code=identity,name=identity,category='registered',stock=0,price=Decimal('1'),cost=Decimal('0')))
        db.add(ImportBatch(id='batch',tenant_id='one',stream='finance:WB:manual%_',source_key='manual_report',payload_hash='c'*64,payload={'DO_NOT_READ':'PRIVATE_RAW'},revision=1,row_count=4))
        for identity,article,amount,sku in [('one','gross','1.00','a'),('two','gross','2.00','b'),('three','fee','-0.02',None),('four','opaque','-5.00',None)]:
            db.add(FinanceLine(id=identity,tenant_id='one',batch_id='batch',source_id=identity,sku_id=sku,day=date(2026,10,1),channel='WB',account='manual%_',article=article,amount=Decimal(amount),quantity=1))
        db.commit()
    with TestClient(app) as client:yield engine,client,user
    engine.dispose()


def configuration(**changes):return {'channel':'WB','account':'manual%_','version':0,'rules':[
    {'source_article':'gross','article_code':'revenue','allocation':'row_sku'},
    {'source_article':'fee','article_code':'storage','allocation':'revenue_proportional'}],
    'source_note':'Explicit manually reviewed interpretation','idempotency_key':str(uuid4()),**changes}


def configure(client,body=None):
    response=client.put(ROOT+'/policy',json=body or configuration());assert response.status_code==200,response.text
    return client.get(ROOT+'/policy',params={'channel':'WB','account':'manual%_'}).json()['policy']


def request(policy,**changes):return {'policy_id':policy['id'],'policy_version':policy['version'],'start':'2026-10-01','end':'2026-10-31',
    'source_batches':[{'id':'batch','revision':1,'payload_hash':'c'*64}],**changes}


def capture_body(client,policy):
    body=request(policy);result=client.post(ROOT+'/preview',json=body);assert result.status_code==200,result.text
    value=result.json();return {**body,'source_hash':value['source_hash'],'preview_hash':value['preview_hash'],'source_note':'Reviewed selected-source calculation only','idempotency_key':str(uuid4())}


def test_independent_metadata_manual_policy_cas_uuid_history_and_no_legacy_writes(fixture):
    engine,client,_=fixture;body=configuration()
    assert {Policy.__tablename__,Configuration.__tablename__,Decision.__tablename__}=={'manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions'}
    assert client.get(ROOT+'/policy',params={'channel':'WB','account':'manual%_'}).json()['version']==0
    first=client.put(ROOT+'/policy',json=body).json();replay=client.put(ROOT+'/policy',json=body).json()
    assert replay['id']==first['id'] and replay['unchanged']
    assert client.put(ROOT+'/policy',json={**body,'source_note':'Changed request'}).status_code==409
    assert client.put(ROOT+'/policy',json=configuration()).status_code==409
    policy=configure(client,configuration(version=1))
    assert policy['version']==2 and not policy['legacy_pnl_changed']
    history=client.get(ROOT+'/configurations',params={'policy_id':policy['id']}).json()
    assert len(history['items'])==2
    with Session(engine) as db:assert len(db.scalars(select(FinanceLine)).all())==4


def test_readonly_preview_selected_partial_cohort_signed_and_unknown_mapping(fixture):
    engine,client,_=fixture;policy=configure(client);sql=[]
    def watch(_c,_u,statement,_p,_ctx,_many):sql.append(statement)
    event.listen(engine,'before_cursor_execute',watch)
    result=client.post(ROOT+'/preview',json=request(policy)).json()
    event.remove(engine,'before_cursor_execute',watch)
    assert result['result']['state']=='unmatched' and result['result']['totals']['registered']=='-2.02'
    assert result['result']['unmatched'][0]['reason']=='no_explicit_mapping'
    assert result['result']['unmatched'][0]['allocated'] is None
    fee=next(row for row in result['result']['items'] if row['source_line_id']=='three')
    assert [row['amount'] for row in fee['shares']]==['-0.01','-0.01']
    assert not result['legacy_pnl_changed'] and result['source']['selected_source_coverage_not_all_account_reports']
    assert not any(statement.startswith(('INSERT','UPDATE','DELETE')) for statement in sql)
    assert all('import_batches.payload,' not in statement for statement in sql)
    assert 'PRIVATE_RAW' not in str(result)


def test_exact_source_revision_scope_tenant_and_config_version_binding(fixture):
    engine,client,user=fixture;policy=configure(client);body=request(policy)
    for changes in ({'policy_version':2},{'source_batches':[{'id':'batch','revision':2,'payload_hash':'c'*64}]},
                    {'source_batches':[{'id':'batch','revision':1,'payload_hash':'b'*64}]}):
        assert client.post(ROOT+'/preview',json={**body,**changes}).status_code==409
    user['tenant_id']='foreign';assert client.post(ROOT+'/preview',json=body).status_code==404;user['tenant_id']='one'
    with engine.begin() as conn:conn.execute(update(ImportBatch).where(ImportBatch.id=='batch').values(stream='finance:WB:other account'))
    assert client.post(ROOT+'/preview',json=body).status_code==409


def test_capture_frozen_replay_source_change_and_immutable_sql_guard(fixture):
    engine,client,_=fixture;policy=configure(client);body=capture_body(client,policy)
    saved=client.post(ROOT+'/decisions',json=body);assert saved.status_code==201,saved.text
    identifier=saved.json()['id']
    assert client.post(ROOT+'/decisions',json=body).json()['unchanged']
    exact=client.get(ROOT+'/decisions/'+identifier).json();assert exact['integrity']=='verified' and exact['historical_frozen_capture_not_current_pnl']
    assert exact['snapshot']['result']['totals']['registered']=='-2.02'
    with engine.begin() as conn:conn.execute(update(ImportBatch).where(ImportBatch.id=='batch').values(revision=2,payload_hash='d'*64))
    assert client.post(ROOT+'/decisions',json=body).json()['id']==identifier
    assert client.post(ROOT+'/decisions',json={**body,'idempotency_key':str(uuid4())}).status_code==409
    for model in (Configuration,Decision):
        for statement in (update(model).values(snapshot_hash='0'*64),delete(model)):
            with engine.connect() as conn:
                with pytest.raises(DatabaseError):conn.execute(statement)
                conn.rollback()


def test_unknown_basis_foreign_sku_and_scope_corruption_are_not_silent_zero(fixture):
    engine,client,_=fixture;policy=configure(client)
    with engine.begin() as conn:conn.execute(update(FinanceLine).where(FinanceLine.article=='gross').values(sku_id='foreign-unavailable'))
    result=client.post(ROOT+'/preview',json=request(policy)).json()['result']
    assert result['state']=='unmatched' and not result['items']
    assert any(item['reason']=='positive_mapped_revenue_basis_missing' for item in result['unmatched'])
    assert 'foreign-unavailable' not in str(result)
    with engine.begin() as conn:conn.execute(update(FinanceLine).where(FinanceLine.id=='four').values(account='wrong-account'))
    result=client.post(ROOT+'/preview',json=request(policy)).json()['result']
    assert result['state']=='insufficient_data' and result['reason']=='registered_line_scope_inconsistent' and result['totals'] is None


def test_sources_metadata_page_excludes_raw_payload_and_cursor_filters(fixture):
    _,client,_=fixture
    page=client.get(ROOT+'/sources',params={'channel':'WB','account':'manual%_','start':'2026-10-01','end':'2026-10-31'}).json()
    assert page['limit']==25 and page['items'][0]['revision']==1
    assert set(page['items'][0])=={'id','revision','payload_hash','registered_batch_rows','account_scope'}
    assert 'PRIVATE_RAW' not in str(page)


@pytest.mark.parametrize('change',[{'version':True},{'version':-1},{'rules':[]},{'rules':[{'source_article':'x','article_code':'fake_tax','allocation':'row_sku'}]},
    {'rules':[{'source_article':'same','article_code':'revenue','allocation':'row_sku'}]*2},{'account':' padded '},{'source_note':'x'},{'extra':True}])
def test_strict_configuration_inputs_fail_before_policy_creation(fixture,change):
    engine,client,_=fixture
    assert client.put(ROOT+'/policy',json=configuration(**change)).status_code==422
    with Session(engine) as db:assert db.scalar(select(Policy.id)) is None


def test_finance_rights_and_capture_hash_changes_fail_without_fact(fixture):
    engine,client,user=fixture;policy=configure(client);body=capture_body(client,policy)
    assert client.post(ROOT+'/decisions',json={**body,'source_hash':'0'*64}).status_code==409
    user['roles']=['viewer']
    for path in ('/catalog','/policy?channel=WB&account=manual%25_','/decisions?policy_id='+policy['id']):assert client.get(ROOT+path).status_code==403
    assert client.post(ROOT+'/preview',json=request(policy)).status_code==403
    assert client.post(ROOT+'/decisions',json=body).status_code==403
    with Session(engine) as db:assert db.scalar(select(Decision.id)) is None


def test_corrupt_replay_snapshot_cannot_acknowledge_success(fixture):
    engine,client,_=fixture;policy=configure(client);body=capture_body(client,policy);saved=client.post(ROOT+'/decisions',json=body).json()
    with engine.begin() as conn:
        conn.execute(text('DROP TRIGGER manual_finance_mapping_decisions_no_update'))
        conn.execute(update(Decision).where(Decision.id==saved['id']).values(snapshot_hash='0'*64))
    assert client.post(ROOT+'/decisions',json=body).status_code==409
    exact=client.get(ROOT+'/decisions/'+saved['id']).json();assert exact['snapshot'] is None and exact['integrity']=='invalid'


def test_oversized_replay_and_current_policy_are_rejected_before_decoding(fixture):
    engine,client,_=fixture;policy=configure(client);body=capture_body(client,policy)
    saved=client.post(ROOT+'/decisions',json=body).json()
    with engine.begin() as conn:
        conn.execute(text('DROP TRIGGER manual_finance_mapping_decisions_no_update'))
        conn.execute(update(Decision).where(Decision.id==saved['id']).values(snapshot={'oversized':'x'*(2*1024*1024)}))
    assert client.post(ROOT+'/decisions',json=body).status_code==409
    exact=client.get(ROOT+'/decisions/'+saved['id'])
    assert exact.status_code==404 and 'snapshot' not in exact.json()
    with engine.begin() as conn:
        conn.execute(text('DROP TRIGGER manual_finance_mapping_policy_guard'))
        conn.execute(update(Policy).where(Policy.id==policy['id']).values(rules=[{'oversized':'x'*65536}]))
    assert client.get(ROOT+'/policy',params={'channel':'WB','account':'manual%_'}).status_code==409


def test_source_row_cap_returns_unknown_totals_not_partial_cohort(fixture,monkeypatch):
    from apps.api.services import finance_mapping as pure
    engine,client,_=fixture;policy=configure(client)
    monkeypatch.setattr(pure,'MAX_ROWS',2)
    response=client.post(ROOT+'/preview',json=request(policy))
    assert response.status_code==200,response.text
    value=response.json()
    assert value['result']['state']=='insufficient_data'
    assert value['result']['totals'] is None and not value['result']['items']
    assert value['source']['complete_within_bounds'] is False
    with Session(engine) as db:assert db.scalar(select(Decision.id)) is None
