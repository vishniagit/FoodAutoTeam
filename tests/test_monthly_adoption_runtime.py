from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError
from apps.api.models import Base, Task, Audit
from apps.api.calendar_models import BusinessCalendar
from apps.api.effort_models import TaskEffort
from apps.api.norm_models import TaskTimeNorm
from apps.api.monthly_adoption_models import MonthlySurveyEvidence, MonthlyAdoptionReport
from apps.api.domains.monthly_adoption import router, SurveyInput, ReportInput, RecordInput
from apps.api.domains import paged_lists
from apps.api.security import actor
from apps.api.services import monthly_adoption_runtime as service

AT=datetime(2030,5,3,12,tzinfo=timezone.utc)
MONTH=date(2030,4,1)
BUYER={'id':'oidc subject arbitrary / utf8 я','tenant_id':'one','roles':['buyer']}
HEAD={'id':'head','tenant_id':'one','roles':['head']}


@pytest.fixture
def source(tmp_path,monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT)
    monkeypatch.setattr(paged_lists,'now',lambda:AT+timedelta(hours=1))
    engine=create_engine('sqlite:///'+str(tmp_path/'monthly.db'))
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for tenant in ('one','two'):
            db.add(Task(id=tenant,tenant_id=tenant,title='Private task name',role='buyer',status='done',due_at=AT,source='manual',type_code='supplier_rfq'))
            db.add(TaskEffort(tenant_id=tenant,task_id=tenant,operation_key='op',idempotency_key='op',request_fingerprint='a'*64,actor='private actor',role='buyer',type_code='supplier_rfq',
                worked_on=date(2030,4,4),minutes=Decimal('75.50'),source_note='PRIVATE note',final_for_task=True,task_snapshot={'title':'PRIVATE task'},
                baseline_snapshot={'basis':'completed_task_active_minutes','period_end':'2030-03-31','minutes_per_task':'60.25'}))
            db.add(TaskTimeNorm(tenant_id=tenant,code='supplier_rfq',minutes=Decimal('12.25'),source_note='PRIVATE normative source'))
        db.commit()
    yield engine
    engine.dispose()


def answer(**extra):
    return SurveyInput(**{'business_month':MONTH,'role':'buyer','expected_revision':0,'idempotency_key':'answer-key',
        'used_platform':True,'usefulness':4,'subjective_saved_hours':'1.25','source_ref':'Manual own survey','note':'private respondent note',**extra})


def report_body(**extra):
    return ReportInput(**{'business_month':MONTH,'expected_roles':['buyer'],'role_scope_source':'Declared scope',**extra})


def client(engine,user):
    app=FastAPI();app.state.engine=engine;app.include_router(router);app.dependency_overrides[actor]=lambda:user
    return TestClient(app)


def counts(engine):
    with Session(engine) as db:return [db.scalar(select(func.count()).select_from(model)) for model in (MonthlySurveyEvidence,MonthlyAdoptionReport,Audit)]


def test_own_survey_exact_idempotency_chain_current_role_and_no_actor_leak(source):
    first=service.submit(source,BUYER,answer());again=service.submit(source,BUYER,answer())
    assert first['id']==again['id'] and again['unchanged'] and counts(source)==[1,0,1]
    assert BUYER['id'] not in json.dumps(first) and 'actor_ref' not in first['answer']
    with pytest.raises(HTTPException) as error:service.submit(source,BUYER,answer(used_platform=False))
    assert error.value.status_code==409
    second=service.submit(source,BUYER,answer(expected_revision=1,previous_hash=first['evidence_hash'],idempotency_key='correction-key',correction_reason='Corrected remembered use',used_platform=False))
    assert second['revision']==2 and counts(source)==[2,0,2]
    value=service.preview(source,HEAD,report_body())['report']['roles'][0]
    assert value['respondents']==1 and value['survey_revisions']==2 and value['reported_users']==0


@pytest.mark.parametrize('role',['finance','head','viewer'])
def test_cannot_answer_for_other_role_even_head_cannot_impersonate(source,role):
    with pytest.raises(HTTPException) as error:service.submit(source,BUYER,answer(role=role))
    assert error.value.status_code==403 and counts(source)==[0,0,0]


def test_stale_correction_and_observation_date_rollback(source):
    first=service.submit(source,BUYER,answer())
    with pytest.raises(HTTPException) as error:service.submit(source,BUYER,answer(idempotency_key='other-key'))
    assert error.value.status_code==409
    with pytest.raises(HTTPException) as error:service.submit(source,BUYER,answer(expected_revision=1,previous_hash=first['evidence_hash'],idempotency_key='correction-key',correction_reason='Corrected record',reported_at=AT-timedelta(seconds=1)))
    assert error.value.status_code==422 and counts(source)==[1,0,1]


def test_report_frozen_sources_three_bases_privacy_and_replay(source):
    service.submit(source,BUYER,answer())
    body=report_body(normative_counts=[{'role':'buyer','type_code':'supplier_rfq','operation_count':3,'source_ref':'Manual monthly counts'}])
    preview=service.preview(source,HEAD,body);value=preview['report']['roles'][0]
    assert value['measured_minutes']=='75.50' and value['baseline_difference_minutes']=='-15.25' and value['normative_estimated_minutes']=='36.75'
    for text in ('PRIVATE','Private task name','private actor',BUYER['id'],'private respondent note'):assert text not in json.dumps(preview)
    saved=service.record(source,HEAD,RecordInput(**body.model_dump(),expected_source_hash=preview['source_hash'],idempotency_key='report-key'))
    assert saved['replay']['matches'] and not saved['company_accepted'] and counts(source)==[1,1,2]
    with Session(source) as db:db.get(Task,'one').status='open';db.commit()
    again=service.record(source,HEAD,RecordInput(**body.model_dump(),expected_source_hash=preview['source_hash'],idempotency_key='report-key'))
    assert again['id']==saved['id'] and again['replay']['matches'] and again['unchanged']


@pytest.mark.parametrize('change',['survey','task','effort','norm','calendar'])
def test_changed_sources_fail_closed_before_record(source,change):
    body=report_body(normative_counts=[{'role':'buyer','type_code':'supplier_rfq','operation_count':3,'source_ref':'Manual declared count'}])
    old=service.preview(source,HEAD,body)
    if change=='survey':service.submit(source,BUYER,answer())
    else:
        with Session(source) as db:
            if change=='task':db.get(Task,'one').status='open'
            elif change=='effort':db.scalar(select(TaskEffort).where(TaskEffort.tenant_id=='one')).minutes=80
            elif change=='norm':db.scalar(select(TaskTimeNorm).where(TaskTimeNorm.tenant_id=='one')).minutes=20
            else:db.add(BusinessCalendar(tenant_id='one',timezone='UTC'))
            db.commit()
    with pytest.raises(HTTPException) as error:service.record(source,HEAD,RecordInput(**body.model_dump(),expected_source_hash=old['source_hash'],idempotency_key='report-key'))
    assert error.value.status_code==409 and counts(source)[1]==0


def test_incomplete_operations_missing_norm_and_invalid_baseline_do_not_fabricate_savings(source):
    with Session(source) as db:
        db.add(TaskEffort(tenant_id='one',task_id='one',operation_key='earlier',idempotency_key='earlier',request_fingerprint='b'*64,actor='actor',role='buyer',type_code='supplier_rfq',
            worked_on=date(2030,3,4),minutes=Decimal('1'),source_note='Earlier operation',task_snapshot={},baseline_snapshot=None))
        db.commit()
    point=service.preview(source,HEAD,report_body())['report']['roles'][0]
    assert point['measured_minutes']=='75.50' and point['baseline_difference_minutes'] is None
    unknown=service.preview(source,HEAD,report_body(normative_counts=[{'role':'buyer','type_code':'unknown','operation_count':4,'source_ref':'Manual source'}]))
    assert unknown['report']['state']=='insufficient_data' and unknown['report']['roles'][0]['measured_minutes'] is None


def test_http_bounded_own_history_foreign_privacy_and_report_permissions(source):
    saved=service.submit(source,BUYER,answer())
    other=client(source,{**BUYER,'id':'different'});own=client(source,BUYER)
    assert other.get('/monthly-adoption/surveys/'+saved['id']).status_code==404
    assert other.get('/monthly-adoption/surveys',params={'role':'buyer','business_month':MONTH.isoformat()}).json()['items']==[]
    response=own.get('/monthly-adoption/surveys',params={'role':'buyer','business_month':MONTH.isoformat(),'limit':1})
    assert response.status_code==200 and response.headers['cache-control']=='no-store' and len(response.json()['items'])==1
    assert 'answer' not in response.json()['items'][0]
    assert own.get('/monthly-adoption/survey-current',params={'role':'buyer','business_month':MONTH.isoformat()}).json()['current']['id']==saved['id']
    assert own.post('/monthly-adoption/report-preview',json={'business_month':MONTH.isoformat()}).status_code==403
    assert client(source,{**BUYER,'roles':['viewer']}).post('/monthly-adoption/surveys',json=answer().model_dump(mode='json')).status_code==403
    assert own.post('/monthly-adoption/surveys',json={**answer().model_dump(mode='json'),'subjective_saved_hours':1.5}).status_code==422


def test_month_close_current_business_timezone_and_future_answer(source,monkeypatch):
    edge=datetime(2030,4,30,22,tzinfo=timezone.utc);monkeypatch.setattr(service,'now',lambda:edge)
    assert service.submit(source,BUYER,answer())['revision']==1
    with Session(source) as db:db.add(BusinessCalendar(tenant_id='one',timezone='UTC'));db.commit()
    with pytest.raises(HTTPException) as error:service.preview(source,HEAD,report_body())
    assert error.value.status_code==422


def test_audit_failure_rolls_back_survey_and_report(source,monkeypatch):
    def fail(*_):raise RuntimeError('synthetic audit failure')
    monkeypatch.setattr(service,'log',fail)
    with pytest.raises(RuntimeError):service.submit(source,BUYER,answer())
    assert counts(source)==[0,0,0]
    body=report_body();value=service.preview(source,HEAD,body)
    with pytest.raises(RuntimeError):service.record(source,HEAD,RecordInput(**body.model_dump(),expected_source_hash=value['source_hash'],idempotency_key='report-key'))
    assert counts(source)==[0,0,0]


def test_report_list_metadata_projection_and_tenant_detail(source):
    body=report_body();value=service.preview(source,HEAD,body)
    saved=service.record(source,HEAD,RecordInput(**body.model_dump(),expected_source_hash=value['source_hash'],idempotency_key='report-key'))
    queries=[]
    def record(_c,_x,sql,*_):queries.append(sql)
    event.listen(source,'before_cursor_execute',record)
    response=client(source,HEAD).get('/monthly-adoption/reports')
    event.remove(source,'before_cursor_execute',record)
    assert response.status_code==200 and len(response.json()['items'])==1
    assert not any('monthly_adoption_reports.snapshot' in q or 'monthly_adoption_reports.source_versions' in q for q in queries)
    assert client(source,{**HEAD,'tenant_id':'two'}).get('/monthly-adoption/reports/'+saved['id']).status_code==404
    assert client(source,HEAD).get('/monthly-adoption/reports/'+saved['id']).json()['replay']['matches']


@pytest.mark.parametrize('model',[MonthlySurveyEvidence,MonthlyAdoptionReport])
def test_orm_append_only_evidence(source,model):
    if model is MonthlySurveyEvidence:service.submit(source,BUYER,answer())
    else:
        body=report_body();value=service.preview(source,HEAD,body)
        service.record(source,HEAD,RecordInput(**body.model_dump(),expected_source_hash=value['source_hash'],idempotency_key='report-key'))
    for verb in ('update','delete'):
        with Session(source) as db:
            row=db.scalar(select(model))
            if verb=='update':row.actor='modified'
            else:db.delete(row)
            with pytest.raises(ValueError,match='append-only'):db.commit()


def test_invalid_declared_scope_or_repeated_count_returns_422_not_unknown_report(source):
    for body in (report_body(expected_roles=['invented']),report_body(normative_counts=[{'role':'buyer','type_code':'supplier_rfq','operation_count':1,'source_ref':'Manual source'}]*2)):
        with pytest.raises(HTTPException) as error:service.preview(source,HEAD,body)
        assert error.value.status_code==422


def test_record_sqlite_write_fence_precedes_source_reads(source):
    body=report_body();value=service.preview(source,HEAD,body);attempts=[]
    other=create_engine(source.url,connect_args={'timeout':0})
    def attempt(_c,_x,sql,*_):
        if 'FROM task_efforts' not in sql or attempts:return
        attempts.append(sql)
        with pytest.raises(OperationalError,match='locked'):
            with other.begin() as connection:connection.exec_driver_sql("UPDATE tasks SET status='open' WHERE id='one'")
    event.listen(source,'before_cursor_execute',attempt)
    try:
        saved=service.record(source,HEAD,RecordInput(**body.model_dump(),expected_source_hash=value['source_hash'],idempotency_key='report-key'))
    finally:event.remove(source,'before_cursor_execute',attempt);other.dispose()
    assert attempts and saved['report']['roles'][0]['baseline_difference_minutes']=='-15.25'


def test_source_cap_unknown_not_partial_aggregate_and_no_private_scalar_columns(source):
    with Session(source) as db:
        for i in range(1000):
            db.add(TaskEffort(tenant_id='one',task_id='one',operation_key=f'op{i}',idempotency_key=f'key{i}',request_fingerprint='c'*64,actor='private',
                role='buyer',type_code='supplier_rfq',worked_on=date(2030,4,4),minutes=1,source_note='PRIVATE',task_snapshot={},baseline_snapshot=None))
        db.commit()
    queries=[]
    def record(_c,_x,sql,*_):queries.append(sql)
    event.listen(source,'before_cursor_execute',record)
    try:value=service.preview(source,HEAD,report_body())
    finally:event.remove(source,'before_cursor_execute',record)
    assert value['source_status']=={'complete':False,'blockers':['monthly_source_record_limit_exceeded']}
    assert value['report']['roles'][0]['measured_minutes'] is None
    assert not any(column in sql for sql in queries for column in ('tasks.title','task_efforts.actor','task_efforts.source_note','task_efforts.task_snapshot','task_time_norms.source_note'))


def test_financial_answer_loses_detail_access_after_role_removed(source):
    user={**BUYER,'roles':['finance','buyer']}
    saved=service.submit(source,user,answer(role='finance'))
    assert client(source,user).get('/monthly-adoption/surveys/'+saved['id']).status_code==200
    assert client(source,BUYER).get('/monthly-adoption/surveys/'+saved['id']).status_code==403
    assert client(source,{**user,'tenant_id':'two'}).get('/monthly-adoption/surveys/'+saved['id']).status_code==404


def test_survey_history_does_not_select_private_answer_json(source):
    service.submit(source,BUYER,answer());queries=[]
    def record(_c,_x,sql,*_):queries.append(sql)
    event.listen(source,'before_cursor_execute',record)
    try:response=client(source,BUYER).get('/monthly-adoption/surveys',params={'role':'buyer','business_month':MONTH.isoformat()})
    finally:event.remove(source,'before_cursor_execute',record)
    assert response.status_code==200
    assert not any('monthly_survey_evidence.evidence,' in sql or 'monthly_survey_evidence.evidence \n' in sql for sql in queries)
    assert 'private respondent note' not in response.text


def test_utf8_request_budget_before_source_queries(source):
    body=report_body(normative_counts=[{'role':'buyer','type_code':'x'*80,'operation_count':1,'source_ref':'😀'*500} for _ in range(1000)])
    with pytest.raises(HTTPException) as error:service.preview(source,HEAD,body)
    assert error.value.status_code==413 and counts(source)==[0,0,0]
