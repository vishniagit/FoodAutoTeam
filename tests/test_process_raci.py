from copy import deepcopy
import os
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,delete,event,select,text,update
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Base
from apps.api.process_map_models import ProcessMap,ProcessMapVersion
from apps.api.raci_models import RACIBase,ProcessRACIRevision as Revision
from apps.api.domains import process_raci

ROOT='/process-raci/map/versions/1'


def seed(engine):
    with Session(engine) as db:
        for tenant,suffix in [('one',''),('other','-foreign')]:
            db.add(ProcessMap(id='map'+suffix,tenant_id=tenant,title='Manual map',version=1,current_version=1,creator='head',idempotency_key='mapkey',fingerprint='a'*64))
            nodes=[{'id':f'node{i}','name':f'Explicit step {i}','kind':'manualTask','process_id':'process','scope_id':'process'} for i in range(2)]
            db.add(ProcessMapVersion(id='version'+suffix,tenant_id=tenant,map_id='map'+suffix,number=1,source_xml='PRIVATE_XML',source_sha256='a'*64,source_note='PRIVATE_SOURCE_NOTE',normalized={'nodes':nodes,'private':'PRIVATE_RAW'},lane_roles={'lane':'buyer'},mappings=[],fingerprint='b'*64,idempotency_key='versionkey',created_by='head'))
        db.commit()


def application(engine,actor):
    app=FastAPI();app.state.engine=engine;app.include_router(process_raci.router);app.dependency_overrides[security.actor]=lambda:actor
    return TestClient(app)


@pytest.fixture
def fixture():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine,tables=[ProcessMap.__table__,ProcessMapVersion.__table__]);RACIBase.metadata.create_all(engine,tables=[Revision.__table__]);seed(engine)
    actor={'id':'head','tenant_id':'one','roles':['head'],'demo':True}
    with application(engine,actor) as client:yield engine,client,actor
    engine.dispose()


def body(client,key='explicit-key',entries=None):
    source=client.get(ROOT+'/source').json()
    return {'revision':source['raci_revision'],'map_head_version':source['map_head_version'],'source_hash':source['source_hash'],
        'effective_on':'2026-10-06','source_note':'Manual discussion record','idempotency_key':key,
        'assignments':entries if entries is not None else [{'node_id':f'node{i}','R':['buyer'],'A':'head','C':['finance'],'I':['designer']} for i in range(2)]}


def test_standalone_metadata_not_shared_runtime():
    assert Base.metadata.tables[Revision.__tablename__] is Revision.__table__
    assert RACIBase is Base
