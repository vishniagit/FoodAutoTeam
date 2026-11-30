from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,update,delete,event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.exc import DatabaseError
from apps.api import security
from apps.api.models import Base,Task,Notification
from apps.api.workspace_models import Employee
from apps.api.role_policy_models import RolePolicy
from apps.api.local_account_models import LocalAccount
from apps.api.models import OIDCSession
from apps.api.access_policy_models import AccessPolicy,AccessPolicyEvidence
from apps.api.personal_delivery_models import PersonalDeliveryBase,PersonalDeliveryPolicy as Policy,PersonalDelivery as Delivery,PersonalDeliveryEvent as Event
from apps.api.services import personal_delivery as service

ROOT='/personal-delivery'
AT=datetime(2026,10,6,12,tzinfo=timezone.utc)

def body(**changes):return {'version':0,'enabled':True,'kinds':['task.overdue'],'timezone':'Europe/Moscow','quiet_start':None,'quiet_end':None,'delay_minutes':0,'include_unassigned':False,'idempotency_key':str(uuid4()),**changes}

def seed(db):
    for identity,subject,roles in [('one','subject-one',['buyer']),('two','subject-two',['buyer']),('finance','subject-finance',['finance'])]:db.add(Employee(id=identity,tenant_id='tenant',subject=subject,name='Never infer identity',roles=roles,active=True,version=1))
    db.add(Task(id='task',tenant_id='tenant',title='Registered operational task',role='buyer',assignee_id='one',source='stock_low',due_at=AT-timedelta(days=1),version=1,status='open'))
    db.add(Notification(id='notice',tenant_id='tenant',kind='task.overdue',object_ref='task',role='buyer',title='Private assigned source',created_at=AT-timedelta(days=1),updated_at=AT-timedelta(days=1)))
    db.commit()

def configure(client,**changes):
    response=client.put(ROOT+'/policy',json=body(**changes));assert response.status_code==200,response.text
    return response.json()

def tick(engine,**kwargs):
    with Session(engine) as db:value=service.tick(db,AT,**kwargs);db.commit();return value

def access_change(engine,subject,**changes):
    from apps.api.services import access_policy_runtime as access
    from apps.api.services.access_policy import subject_hash
    config={'grants':[],'denies':[],'blocked':False,'brands':{'mode':'all'},'categories':{'mode':'all'},**changes}
    admin={'id':'verified-admin','tenant_id':'tenant','roles':['admin']}
    with Session(engine) as db:
        request=access.Input(version=0,identity_source={'kind':'manual_verified_subject','subject':subject},configuration=config,source_ref='Manual policy',source_note='Explicit policy review',idempotency_key=uuid4())
        access.save(db,admin,subject_hash(subject),request);db.commit()

@pytest.mark.parametrize('at,expected',[(datetime(2026,3,29,0,30,tzinfo=timezone.utc),'2026-03-29T01:30:00+00:00'),(datetime(2026,10,25,0,30,tzinfo=timezone.utc),'2026-10-25T02:30:00+00:00')])
def test_quiet_dst_gap_and_fold_walk_utc(at,expected):
    policy=SimpleNamespace(timezone='Europe/Berlin',delay_minutes=0,quiet_start='01:00',quiet_end='03:30')
    assert service.ready_at(at,policy).isoformat()==expected
