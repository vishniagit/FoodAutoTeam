from datetime import timedelta
import pytest
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Task,SKU,Rule,now
from apps.api.task_transition_models import TaskTransitionFact as Fact
from apps.api.services.operations import exception_task,resolve_task
from apps.api.services import task_transitions
from test_api import client,login
from test_crm_design import customer,deal
from apps.api.services.automation import run_rule
from apps.api.domains.contracts import close_tasks as close_contract
from apps.api.domains.samples import close_tasks as close_sample
from types import SimpleNamespace


def facts(identity):
    with Session(app.state.engine) as db:
        return list(db.scalars(select(Fact).where(Fact.task_id==identity).order_by(Fact.new_version)))


def test_real_crm_followup_creation_cancel_and_replay_has_no_false_event(client):
    login(client);entry=deal(client,customer(client))
    response=client.post('/crm/deals/'+entry['id']+'/activities',json={'kind':'call','text':'Arrange registered followup'})
    assert response.status_code==201,response.text
    identity=response.json()['task_id'];created=facts(identity)
    assert len(created)==1 and created[0].kind=='created' and created[0].source_kind=='crm.followup_created'
    closed=client.patch('/crm/deals/'+entry['id'],json={'version':1,'stage':'lost','reason':'Cancelled demand'})
    assert closed.status_code==200,closed.text
    rows=facts(identity)
    assert [row.to_status for row in rows]==['open','cancelled']
    assert rows[1].source_kind=='crm.deal_terminal' and rows[1].duration_us is not None
    assert client.patch('/crm/deals/'+entry['id'],json={'version':1,'stage':'lost','reason':'Cancelled demand'}).status_code in {409,422}
    assert len(facts(identity))==2


def test_condition_creation_existing_reuse_and_atomic_closure(client):
    login(client)
    with Session(app.state.engine) as db:
        task=exception_task(db,'demo','design_review','synthetic-condition','Review registered condition','product_manager')
        identity=task.id
        assert exception_task(db,'demo','design_review','synthetic-condition','Same task','product_manager').id==identity
        resolve_task(db,'demo','design_review','synthetic-condition')
        db.commit()
    rows=facts(identity)
    assert len(rows)==2 and rows[0].kind=='created' and rows[1].to_status=='done'
    assert rows[1].interval_basis=='observed_creation' and rows[1].duration_us is not None
    assert all(row.actor_hash is None for row in rows)


def test_condition_fact_failure_rolls_back_status_and_all_evidence(client,monkeypatch):
    login(client)
    with Session(app.state.engine) as db:
        task=exception_task(db,'demo','design_review','rollback-condition','Review registered condition','product_manager')
        identity=task.id;db.commit()
    original=task_transitions.append
    def fail(*args,**kwargs):
        original(*args,**kwargs)
        raise RuntimeError('Synthetic downstream transaction failure')
    monkeypatch.setattr(task_transitions,'append',fail)
    with Session(app.state.engine) as db:
        with pytest.raises(RuntimeError):resolve_task(db,'demo','design_review','rollback-condition')
        db.rollback()
    with Session(app.state.engine) as db:
        row=db.get(Task,identity)
        assert row.status=='open' and row.version==1
        assert db.scalar(select(func.count()).select_from(Fact).where(Fact.task_id==identity))==1


def test_real_template_creation_freezes_type_and_unobserved_legacy_closure(client):
    login(client)
    templates=client.get('/task-types').json()['rows']
    item=next(value for value in templates if value['role']=='buyer')
    response=client.post('/task-types/'+item['code']+'/create',json={'title':'Actual template task'})
    assert response.status_code==201,response.text
    row=facts(response.json()['id'])[0]
    assert row.task_role=='buyer' and row.task_type_code==item['code'] and row.mode=='manual'
    with Session(app.state.engine) as db:
        legacy=Task(tenant_id='demo',source='legacy_condition',object_ref='legacy-ref',title='Old task',role='buyer',due_at=now()+timedelta(days=1))
        db.add(legacy);db.flush();identity=legacy.id;resolve_task(db,'demo','legacy_condition','legacy-ref');db.commit()
    legacy=facts(identity)
    assert len(legacy)==1 and legacy[0].kind=='status_changed' and legacy[0].duration_us is None
    assert legacy[0].unknown_reason=='no_observed_interval_start'


@pytest.mark.parametrize('kind',['contract_review','sample_action'])
def test_parent_workflow_closure_records_only_actual_active_transition(client,kind):
    login(client)
    with Session(app.state.engine) as db:
        task=exception_task(db,'demo',kind,'workflow-parent','Complete parent workflow','buyer')
        identity=task.id
        parent=SimpleNamespace(id='workflow-parent',tenant_id='demo')
        if kind=='contract_review':close_contract(db,parent);close_contract(db,parent)
        else:close_sample(db,parent,kind);close_sample(db,parent,kind)
        db.commit()
    rows=facts(identity)
    assert len(rows)==2 and rows[1].to_status=='done'
    assert rows[1].mode=='domain_condition' and rows[1].old_version==1 and rows[1].new_version==2


def test_real_stock_rule_creation_and_resolution_has_separate_rule_facts(client):
    login(client)
    with Session(app.state.engine) as db:
        sku=SKU(tenant_id='fact-rule',code='FACT-RULE',name='Registered stock rule',category='Synthetic',status='active',stock=1,price=100,cost=20)
        rule=Rule(tenant_id='fact-rule',kind='stock_low',enabled=True,threshold=5)
        db.add_all([sku,rule]);db.flush();at=now()
        actor={'id':'system:scheduler','tenant_id':'fact-rule'}
        assert run_rule(db,rule,actor,at)['created']==1
        assert run_rule(db,rule,actor,at)['created']==0
        task=db.scalar(select(Task).where(Task.tenant_id=='fact-rule',Task.source=='stock_low'))
        identity=task.id;sku.stock=10;db.flush()
        assert run_rule(db,rule,actor,at+timedelta(seconds=2))['closed']==1
        db.commit()
    rows=facts(identity)
    assert len(rows)==2 and all(row.mode=='rule' and row.source_kind=='rule.stock_low' for row in rows)
    assert rows[1].duration_us==2000000
