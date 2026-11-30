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
