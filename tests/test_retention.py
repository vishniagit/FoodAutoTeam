from datetime import timedelta
import pytest
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import now,Audit,Task
from apps.api.queue_models import WorkerCycle,QueueDelivery
from apps.api.workspace_models import OutboxEvent
from apps.api.retention_models import RetentionPlan,RetentionExecution
from apps.api.security import actor,ROLES
from test_api import client,login

POLICY={'version':0,'enabled':True,'days':30,'batch_size':2}

def configure(client,**extra):
    login(client)
    response=client.put('/retention/policy',json={**POLICY,**extra})
    assert response.status_code==200,response.text
    return response.json()
def cycles(tenant='demo',count=4,days=40,status='succeeded',finished=True):
    with Session(app.state.engine) as db:
        rows=[WorkerCycle(tenant_id=tenant,started_at=now()-timedelta(days=days+1),finished_at=now()-timedelta(days=days) if finished else None,
            status=status,summary={'private':'PRIVATE-WORKER-DIAGNOSTICS'}) for _ in range(count)]
        db.add_all(rows);db.commit();return [row.id for row in rows]
def preview(client):
    response=client.post('/retention/preview')
    assert response.status_code==200,response.text
    return response.json()
def execute(client,plan,key='cleanup-test-001',**extra):
    return client.post(f"/retention/plans/{plan['id']}/execute",json={'version':plan['version'],'policy_version':plan['policy_version'],'idempotency_key':key,**extra})
def remaining():
    with Session(app.state.engine) as db:return set(db.scalars(select(WorkerCycle.id)))

@pytest.mark.parametrize('role',ROLES)
def test_permissions(client,role):
    login(client,role)
    allowed=role in {'head','admin'}
    assert client.get('/retention').status_code==(200 if allowed else 403)
    assert client.post('/retention/preview').status_code==(200 if allowed else 403)
    assert client.put('/retention/policy',json=POLICY).status_code==(200 if allowed else 403)
    assert client.post('/retention/plans/unknown/execute',json={'version':1,'policy_version':1,'idempotency_key':'key-for-test'}).status_code==(404 if allowed else 403)

def test_disabled_default_preview_no_delete_and_cas(client):
    login(client);ids=cycles()
    report=client.get('/retention').json()
    assert report['policy']=={'enabled':False,'days':30,'batch_size':100,'version':0} and not report['automatic_cleanup']
    plan=preview(client)
    assert plan['selected_count']==4 and remaining()==set(ids)
    assert execute(client,plan).status_code==422
    configure(client)
    assert execute(client,plan).status_code==409
    assert client.put('/retention/policy',json=POLICY).status_code==409
    assert remaining()==set(ids)

@pytest.mark.parametrize('extra',[{'days':6},{'days':3651},{'days':7.1},{'days':True},{'batch_size':0},{'batch_size':1001},{'enabled':'yes'},{'version':False},{'scope':'all_business'}])
def test_configuration_bounds(client,extra):
    login(client)
    assert client.put('/retention/policy',json={**POLICY,**extra}).status_code==422

def test_frozen_bounded_batch_preserves_business_audit_and_running(client):
    configure(client)
    old=cycles();foreign=cycles('foreign');recent=cycles(days=1);running=cycles(status='running',finished=False);invalid=cycles(status='running')
    with Session(app.state.engine) as db:
        before_audit=db.scalar(select(func.count()).select_from(Audit));before_tasks=db.scalar(select(func.count()).select_from(Task))
        event=OutboxEvent(tenant_id='demo',event_type='unknown',payload={'secret':'PRIVATE-BUSINESS-EVENT'});db.add(event);db.flush()
        db.add(QueueDelivery(tenant_id='demo',event_id=event.id));db.commit();event_id=event.id
    plan=preview(client)
    assert plan['selected_count']==2 and plan['eligible_count']==4
    assert 'selected_ids' not in plan and 'PRIVATE' not in client.get('/retention').text
    extra_old=cycles(count=1)
    response=execute(client,plan)
    assert response.status_code==200,response.text
    assert response.json()['deleted_count']==2
    assert len(set(old)&remaining())==2 and set(foreign+recent+running+invalid+extra_old)<=remaining()
    with Session(app.state.engine) as db:
        assert db.get(OutboxEvent,event_id) and db.scalar(select(QueueDelivery).where(QueueDelivery.event_id==event_id))
        assert db.scalar(select(func.count()).select_from(Task))==before_tasks
        assert db.scalar(select(func.count()).select_from(Audit))==before_audit+1
        audit=db.scalar(select(Audit).where(Audit.action=='retention.worker_cycles_removed'))
        assert set(audit.detail)=={'deleted_count','selected_count','cutoff','policy_version','resource'}
        assert 'PRIVATE' not in str(audit.detail)
    assert execute(client,plan).json()['id']==response.json()['id']
    assert execute(client,plan,key='another-cleanup-key').status_code==409
    assert len(set(old)&remaining())==2

def test_policy_change_and_idempotency_binding(client):
    configure(client);cycles()
    first=preview(client);other=preview(client)
    assert execute(client,first).status_code==200
    assert execute(client,other).status_code==409
    assert client.put('/retention/policy',json={**POLICY,'version':1,'days':31}).status_code==200
    assert execute(client,other,key='cleanup-test-002').status_code==409
    assert execute(client,first).status_code==200

def test_revalidates_eligibility_without_expanding_plan(client):
    configure(client);cycles(count=2)
    plan=preview(client)
    with Session(app.state.engine) as db:
        saved=db.get(RetentionPlan,plan['id']);one=db.get(WorkerCycle,saved.selected_ids[0]);one.status='running';one.finished_at=None;db.commit()
    late=cycles(count=2)
    response=execute(client,plan)
    assert response.status_code==200 and response.json()['deleted_count']==1
    assert set(late)<=remaining()

def test_tenant_isolation_and_overlapping_plans(client):
    configure(client);cycles(count=3)
    first=preview(client);second=preview(client)
    app.dependency_overrides[actor]=lambda:{'id':'foreign','tenant_id':'foreign','roles':['head']}
    assert client.get('/retention').json()['policy']['version']==0
    assert execute(client,first).status_code==404
    app.dependency_overrides.clear()
    assert execute(client,first).json()['deleted_count']==2
    assert execute(client,second,key='cleanup-test-002').json()['deleted_count']==0
    assert len(remaining())==1

def test_audit_failure_rolls_back_delete_and_plan_claim(client,monkeypatch):
    configure(client);ids=cycles(count=2);plan=preview(client)
    import apps.api.services.retention as retention
    def broken(*args):raise RuntimeError('audit writer failed')
    with monkeypatch.context() as patch:
        patch.setattr(retention,'log',broken)
        with pytest.raises(RuntimeError):execute(client,plan)
    assert remaining()==set(ids)
    with Session(app.state.engine) as db:
        assert db.get(RetentionPlan,plan['id']).state=='previewed'
        assert db.scalars(select(RetentionExecution)).all()==[]
    assert execute(client,plan).status_code==200

def test_exact_cutoff_and_empty_plan(client):
    configure(client)
    from apps.api.services.retention import preview as create_plan
    instant=now()
    with Session(app.state.engine) as db:
        cutoff=instant-timedelta(days=30)
        equal=WorkerCycle(tenant_id='demo',started_at=cutoff-timedelta(hours=1),finished_at=cutoff,status='failed')
        db.add(equal);db.flush();saved=create_plan(db,'demo',instant);db.commit()
        assert saved.eligible_count==0 and saved.selected_ids==[]
        payload={'id':saved.id,'version':saved.version,'policy_version':saved.policy_version}
    assert execute(client,payload).json()['deleted_count']==0
    assert len(remaining())==1

def test_anonymous_denied(client):
    assert client.get('/retention').status_code==401
    assert client.post('/retention/preview').status_code==401
    assert client.put('/retention/policy',json=POLICY).status_code==401

def test_maximum_batch_enforced_and_leftovers_reported(client):
    configure(client,batch_size=1000)
    cycles(count=1003)
    plan=preview(client)
    assert plan['eligible_count']==1003 and plan['selected_count']==1000
    assert execute(client,plan).json()['deleted_count']==1000
    assert len(remaining())==3
