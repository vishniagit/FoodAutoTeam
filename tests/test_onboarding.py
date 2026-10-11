from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Audit
from apps.api.workspace_models import Employee, ProductLink
from apps.api.analytics_models import DataSourceFreshness
from apps.api.onboarding_models import OnboardingConfirmation
from apps.api.security import actor, ROLES
from test_api import client,login

BODY={'version':0,'status':'confirmed','source_note':'Протокол приёмки команды',
      'evidence_note':'Результат проверки реального процесса внесён руководителем','observed_on':'2020-01-01'}


def check(client,key):
    return next(row for row in client.get('/onboarding').json()['configuration'] if row['key']==key)


def test_no_anonymous_and_demo_not_real_employee(client):
    assert client.get('/onboarding').status_code==401
    login(client)
    response=client.get('/onboarding')
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    report=response.json()
    assert report['demo_session'] and not report['production_ready'] and not report['external_systems_verified']
    assert report['summary']['human_confirmed']==0
    assert check(client,'owner')['state']=='missing'
    with Session(app.state.engine) as db:
        db.add_all([Employee(tenant_id='demo',name='Демонстрационный руководитель',subject='demo:head',roles=['head']),
                    Employee(tenant_id='demo',name='Непривязанный администратор',roles=['admin'])]);db.commit()
    assert check(client,'owner')['state']=='missing'


@pytest.mark.parametrize('role',ROLES)
def test_read_and_confirm_permissions(client,role):
    login(client,role)
    assert client.get('/onboarding').status_code==200
    saved=client.put('/onboarding/confirmations/process_raci',json=BODY)
    assert saved.status_code==(200 if role in {'head','admin'} else 403)


def test_cas_audit_private_evidence_and_tenant(client):
    login(client)
    values={**BODY,'source_note':'CONFIDENTIAL-PROTOCOL-REFERENCE','evidence_note':'CONFIDENTIAL-FINANCIAL-RESULT'}
    first=client.put('/onboarding/confirmations/golden_validation',json=values)
    assert first.status_code==200 and first.json()['version']==1
    assert client.put('/onboarding/confirmations/golden_validation',json=values).status_code==409
    assert 'CONFIDENTIAL-FINANCIAL-RESULT' in client.get('/onboarding').text
    login(client,'buyer')
    report=client.get('/onboarding')
    assert 'CONFIDENTIAL' not in report.text
    item=next(row for row in report.json()['confirmations'] if row['key']=='golden_validation')
    assert item['status']=='confirmed' and not {'source_note','evidence_note','actor'}&set(item)
    login(client)
    assert client.put('/onboarding/confirmations/golden_validation',json={**values,'version':1,'status':'rejected'}).status_code==200
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(Audit).where(Audit.action=='onboarding.confirmation_recorded')).all())==2
    app.dependency_overrides[actor]=lambda:{'id':'foreign','tenant_id':'foreign','roles':['head']}
    foreign=client.get('/onboarding').json()
    assert all(row['version']==0 for row in foreign['confirmations'])
    assert client.put('/onboarding/confirmations/golden_validation',json=values).status_code==200
    with Session(app.state.engine) as db:assert len(db.scalars(select(OnboardingConfirmation)).all())==2


def test_expiry_and_reconfirmation_do_not_claim_automatic_uat(client):
    login(client)
    body={**BODY,'expires_on':'2020-01-02'}
    assert client.put('/onboarding/confirmations/uat_finance',json=body).status_code==200
    item=next(row for row in client.get('/onboarding').json()['confirmations'] if row['key']=='uat_finance')
    assert item['status']=='expired' and not item['automatically_verified']
    assert client.put('/onboarding/confirmations/uat_finance',json={**body,'version':1,'expires_on':None}).status_code==200
    report=client.get('/onboarding').json()
    assert report['summary']['human_confirmed']==1 and not report['production_ready']


@pytest.mark.parametrize('extra',[
    {'source_note':' '},{'evidence_note':' '},{'observed_on':'2099-01-01'},
    {'expires_on':'2019-12-31'},{'status':'automatically_passed'},{'version':True},
])
def test_invalid_confirmation_atomic(client,extra):
    login(client)
    assert client.put('/onboarding/confirmations/process_raci',json={**BODY,**extra}).status_code==422
    with Session(app.state.engine) as db:assert db.scalars(select(OnboardingConfirmation)).all()==[]
    assert client.put('/onboarding/confirmations/unknown',json=BODY).status_code==404


def test_configuration_tracks_real_saved_settings_and_no_foreign_data(client):
    login(client)
    roles=['head','product_manager','analyst','buyer','logistician','designer','marketplace_manager','finance']
    with Session(app.state.engine) as db:
        employee=Employee(tenant_id='demo',name='PRIVATE-NAME',subject='PRIVATE-SSO-ID',roles=roles)
        db.add(employee)
        db.add(Employee(tenant_id='foreign',name='FOREIGN-NAME',subject='FOREIGN-SSO-ID',roles=['admin']))
        for row in db.scalars(select(SKU).where(SKU.tenant_id=='demo')):row.status='draft'
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'));sku.status='active';sku.brand='Бренд';sku.ean='4006381333931';sku.channels=['WB']
        db.add_all([ProductLink(tenant_id='demo',sku_id=sku.id,system=system,account='PRIVATE-ACCOUNT',external_id='PRIVATE-ID-'+system,status='confirmed') for system in ('onec','wb')])
        db.commit()
    assert check(client,'owner')['state']=='ready'
    assert check(client,'role_coverage')['state']=='ready'
    assert check(client,'catalog')['state']=='ready' and check(client,'links')['state']=='ready'
    calendar=client.get('/business-calendar').json();assert client.put('/business-calendar',json=calendar).status_code==200
    assert check(client,'calendar')['state']=='ready'
    assert client.put('/time-norms/stock_low',json={'version':0,'minutes':'15','source_note':'Замеры команды'}).status_code==200
    assert check(client,'norms')['state']=='ready'
    assert client.put('/approval-policies/content_card',json={'version':0,'enabled':True,'roles':['designer']}).status_code==200
    assert check(client,'approvals')['state']=='ready'
    body=client.get('/onboarding').text
    assert 'PRIVATE-' not in body and 'FOREIGN-' not in body
    with Session(app.state.engine) as db:
        row=db.scalar(select(Employee).where(Employee.tenant_id=='demo',Employee.subject=='PRIVATE-SSO-ID'));row.active=False;db.commit()
    assert check(client,'owner')['state']=='missing' and check(client,'approvals')['state']=='incomplete'


def test_freshness_requires_actual_rows_and_current_declaration(client,monkeypatch):
    login(client)
    at=datetime(2030,1,1,12,tzinfo=timezone.utc)
    monkeypatch.setattr('apps.api.services.onboarding.now',lambda:at)
    with Session(app.state.engine) as db:
        db.add(DataSourceFreshness(tenant_id='demo',source_key='catalog',expected_interval_hours=24,declared_as_of=at,source_note='PRIVATE-SOURCE'))
        db.add(DataSourceFreshness(tenant_id='foreign',source_key='sales_history',expected_interval_hours=24,declared_as_of=at,source_note='FOREIGN-SOURCE'))
        db.commit()
    assert check(client,'freshness')['state']=='ready'
    assert 'PRIVATE-SOURCE' not in client.get('/onboarding').text
    with Session(app.state.engine) as db:
        row=db.scalar(select(DataSourceFreshness).where(DataSourceFreshness.tenant_id=='demo'));row.declared_as_of=at-timedelta(hours=25);db.commit()
    assert check(client,'freshness')['state']=='incomplete'
    with Session(app.state.engine) as db:
        row=db.scalar(select(DataSourceFreshness).where(DataSourceFreshness.tenant_id=='demo'));row.declared_as_of=at+timedelta(hours=1);db.commit()
    assert check(client,'freshness')['state']=='incomplete'
