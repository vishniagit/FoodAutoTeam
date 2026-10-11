"""Native transaction proof in disposable schemas only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
import os
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select, text, func
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.models import Task, Audit
from apps.api.monthly_adoption_models import MonthlySurveyEvidence,MonthlyAdoptionReport
from apps.api.domains.monthly_adoption import SurveyInput,ReportInput,RecordInput
from apps.api.services import monthly_adoption_runtime as service

AT=datetime(2030,5,5,12,tzinfo=timezone.utc)
USER={'id':'actor','tenant_id':'one','roles':['buyer']}
HEAD={**USER,'id':'head','roles':['head']}


@pytest.fixture
def source(monkeypatch):
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL not configured')
    schema='monthly_runtime_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        migrate(engine);monkeypatch.setattr(service,'now',lambda:AT)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def answer(**extra):return SurveyInput(**{'business_month':date(2030,4,1),'role':'buyer','expected_revision':0,'idempotency_key':'answer-key',
    'source_ref':'Synthetic native survey','used_platform':True,**extra})


def test_native_concurrent_same_answer_retry_has_one_immutable_row(source):
    def submit():
        try:return service.submit(source,USER,answer())
        except HTTPException as error:return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:submit(),range(2)))
    assert any(isinstance(row,dict) for row in results)
    assert all(isinstance(row,dict) or row==409 for row in results)
    again=service.submit(source,USER,answer())
    assert again['unchanged']
    with Session(source) as db:
        assert db.scalar(select(func.count()).select_from(MonthlySurveyEvidence))==1
        assert db.scalar(select(func.count()).select_from(Audit))==1


def test_native_parallel_corrections_cas_only_one_current_revision(source):
    first=service.submit(source,USER,answer())
    def correction(key):
        try:return service.submit(source,USER,answer(expected_revision=1,previous_hash=first['evidence_hash'],idempotency_key=key,correction_reason='Synthetic correction'))
        except HTTPException as error:return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(correction,['second-key','third-key']))
    assert sum(isinstance(row,dict) for row in results)==1 and 409 in results
    with Session(source) as db:assert db.scalar(select(func.count()).select_from(MonthlySurveyEvidence))==2
    assert service.preview(source,HEAD,ReportInput(business_month=date(2030,4,1)))['report']['roles'][0]['survey_revisions']==2


def test_native_report_snapshot_and_audit_rollback(source,monkeypatch):
    service.submit(source,USER,answer());body=ReportInput(business_month=date(2030,4,1))
    value=service.preview(source,HEAD,body)
    def fail(*_):raise RuntimeError('Synthetic rollback')
    original=service.log;monkeypatch.setattr(service,'log',fail)
    record=RecordInput(**body.model_dump(),expected_source_hash=value['source_hash'],idempotency_key='report-key')
    with pytest.raises(RuntimeError):service.record(source,HEAD,record)
    with Session(source) as db:assert db.scalar(select(func.count()).select_from(MonthlyAdoptionReport))==0
    monkeypatch.setattr(service,'log',original)
    saved=service.record(source,HEAD,record)
    assert saved['replay']['matches'] and service.record(source,HEAD,record)['unchanged']


def test_native_calendar_default_cannot_change_during_capture(source,monkeypatch):
    original=service.capture_source;probes=[]
    def capture(db,*args,**kwargs):
        result=original(db,*args,**kwargs)
        with source.connect() as independent:
            independent.execute(text("SET lock_timeout='100ms'"))
            try:independent.execute(text("INSERT INTO business_calendars (id,tenant_id,created_at,updated_at,timezone,workweek,start_minute,end_minute,overrides,version) VALUES ('calendar','one',now(),now(),'UTC','[]',540,1080,'[]',1)"))
            except Exception as error:
                probes.append(getattr(getattr(error,'orig',None),'sqlstate',None));independent.rollback()
            else:raise AssertionError('Calendar source changed during frozen capture')
        return result
    body=ReportInput(business_month=date(2030,4,1));value=service.preview(source,HEAD,body)
    monkeypatch.setattr(service,'capture_source',capture)
    saved=service.record(source,HEAD,RecordInput(**body.model_dump(),expected_source_hash=value['source_hash'],idempotency_key='report-key'))
    assert probes==['55P03'] and saved['timezone']=='Europe/Moscow'
    with Session(source) as db:assert db.scalar(select(func.count()).select_from(Task))==0
