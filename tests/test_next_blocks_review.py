"""Cross-block acceptance for content identity, launch readiness and team counts."""
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from test_api import client, login
from test_content_quality import setup_card
from test_sales_decisions import commercial

from apps.api.main import app
from apps.api.models import SKU, Task, now
from apps.api.workspace_models import ContentCard, Supplier, PurchaseOrder, Receipt, QualityDocument
from apps.api.food_models import FoodSpecification
from apps.api.discovery_models import DevelopmentDossier
from apps.api.marketplace_work_models import MarketplaceOffer as Offer, MarketplaceFact as Fact
from apps.api.services import content_v2, development, workload_v2, workspace_signals, tasks_v2
from apps.api.workspace_v2_models import WorkspaceSignalRule
from apps.api.services.task_transitions import record_created, change_status


def test_two_accounts_keep_distinct_content_identity_and_task_refs(client, commercial, monkeypatch):
    _,offers=commercial
    with Session(app.state.engine) as db:
        accounts=[db.get(Offer,identity).account_id for identity in offers]
        db.execute(delete(Fact).where(Fact.tenant_id=='demo',Fact.account_id.in_(accounts),Fact.kind=='sales'))
        for index,account in enumerate(accounts):
            db.add(Fact(tenant_id='demo',account_id=account,kind='sales',source_id='review-card-sales',external_sku='123',
                day=content_v2.moscow_today()-timedelta(days=1),category='sale',quantity=index+2,raw={},payload_hash='a'*64,job_id='synthetic'))
        db.commit()
    monkeypatch.setattr(content_v2,'latest_cards',lambda *_:{(account,'123'):({'nmID':123,'title':'Content '+str(index),'photos':[]},now()) for index,account in enumerate(accounts)})
    monkeypatch.setattr(content_v2,'ozon_cards',lambda *_:{})
    with Session(app.state.engine) as db:
        rows=content_v2.audit(db,{'id':'test','tenant_id':'demo','roles':['head']})['items']
    assert len(rows)==2
    assert len({row['ref'] for row in rows})==2
    assert len({row['task_ref'] for row in rows})==2
    assert {row['account_id'] for row in rows}==set(accounts)
    assert {row['account_id']:row['units_week'] for row in rows}=={account:index+2 for index,account in enumerate(accounts)}
    legacy=rows[0]['legacy_task_ref']
    response=client.post('/v2/products/content/task',json={'ref':legacy})
    assert response.status_code==409,response.text
    tasks=[]
    for row in rows:
        response=client.post('/v2/products/content/task',json={'ref':row['task_ref']})
        assert response.status_code==200,response.text
        tasks.append(response.json()['task_id'])
        assert row['account'] in response.json()['title']
        again=client.post('/v2/products/content/task',json={'ref':row['task_ref']})
        assert again.status_code==200 and again.json()['task_id']==tasks[-1],again.text
    assert len(set(tasks))==2


def test_unambiguous_legacy_content_task_is_kept_and_upgraded(client, commercial, monkeypatch):
    sku,offers=commercial
    with Session(app.state.engine) as db:
        account=db.get(Offer,offers[0]).account_id
    monkeypatch.setattr(content_v2,'latest_cards',lambda *_:{(account,'123'):({'nmID':123,'title':'Legacy content','photos':[]},now())})
    monkeypatch.setattr(content_v2,'ozon_cards',lambda *_:{})
    legacy=sku+':wb:123'
    with Session(app.state.engine) as db:
        task=Task(tenant_id='demo',title='Legacy task',role='designer',source=content_v2.TASK_SOURCE,object_ref=legacy,due_at=now())
        db.add(task);db.commit();identity=task.id
    before=client.get('/v2/products/'+sku+'/content')
    assert before.status_code==200,before.text
    row=before.json()['cards'][0]
    assert row['task']['id']==identity
    response=client.post('/v2/products/content/task',json={'ref':legacy})
    assert response.status_code==200 and response.json()['task_id']==identity,response.text
    with Session(app.state.engine) as db:
        assert db.get(Task,identity).object_ref==row['task_ref']


@pytest.mark.parametrize('account_count',[1,2])
def test_legacy_signal_members_are_replaced_only_for_one_known_account(client, commercial, monkeypatch, account_count):
    _,offers=commercial
    with Session(app.state.engine) as db:
        accounts=[db.get(Offer,identity).account_id for identity in offers[:account_count]]
    monkeypatch.setattr(content_v2,'latest_cards',lambda *_:{(account,'123'):({'nmID':123,'title':'Signal review','photos':[],'dimensions':{'isValid':False}},now()) for account in accounts})
    monkeypatch.setattr(content_v2,'ozon_cards',lambda *_:{})
    with Session(app.state.engine) as db:
        rule=db.scalar(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id=='demo',WorkspaceSignalRule.code=='S9'))
        if rule is None:
            rule=WorkspaceSignalRule(tenant_id='demo',code='S9',mode='active',config={});db.add(rule);db.flush()
        else:rule.mode='active'
        # S9 always observes declaration/dimension errors, including unsold cards.
        row=Task(tenant_id='demo',title='Legacy group',role='designer',source='v2.s9',object_ref='issue:wb:dimensions',due_at=now(),
            sla_snapshot={'signal_group':{'title':'Не указаны габариты','items':[{'ref':'123','label':'Legacy WB 123','href':'/products/content'}]}})
        db.add(row);db.flush()
        workspace_signals.run(db,rule)
        members=row.sla_snapshot['signal_group']['items']
        if account_count==1:
            assert all(member['ref']!='123' for member in members),members
        else:
            assert any(member['ref']=='123' and member.get('observed') is False for member in members),members
        active,known=workspace_signals.candidates(db,rule,now())
        assert ('123' in known)==(account_count==1)


def test_ambiguous_legacy_task_context_does_not_choose_first_seller(client, commercial, monkeypatch):
    sku,offers=commercial
    with Session(app.state.engine) as db:
        accounts=[db.get(Offer,identity).account_id for identity in offers]
    monkeypatch.setattr(content_v2,'latest_cards',lambda *_:{(account,'123'):({'nmID':123,'title':'Context review','photos':[]},now()) for account in accounts})
    monkeypatch.setattr(content_v2,'ozon_cards',lambda *_:{})
    with Session(app.state.engine) as db:
        task=Task(tenant_id='demo',title='Ambiguous legacy',role='designer',source='v2.content',object_ref='wb:123',due_at=now())
        db.add(task);db.flush()
        skus,refs,_=tasks_v2.lookups(db,'demo',[task])
        assert tasks_v2.sku_of(task,skus,refs) is None
        task.object_ref=sku+':wb:123'
        context=tasks_v2.context(db,{'id':'review','tenant_id':'demo','roles':['head']},task)
        assert context['title']=='Уточните кабинет карточки',context
        assert context['facts']==[],context


def test_placeholder_cannot_bypass_submission_checks_via_direct_approval(client):
    card,_,_=setup_card(client)
    with Session(app.state.engine) as db:
        db.get(ContentCard,card).description='Черновик описания';db.commit()
    assert client.post('/content-cards/'+card+'/workflow',json={'version':1,'action':'submit'}).status_code==422
    response=client.post('/content-cards/'+card+'/approve',json={'version':1})
    assert response.status_code==422,response.text


def test_approval_is_visible_in_content_workflow_history(client):
    card,_,_=setup_card(client)
    response=client.post('/content-cards/'+card+'/workflow',json={'version':1,'action':'submit'});assert response.status_code==200,response.text
    response=client.post('/content-cards/'+card+'/approve',json={'version':2});assert response.status_code==200,response.text
    history=client.get('/content-cards/'+card+'/workflow').json()['items']
    assert any(item['status']=='approved' and item['version']==3 for item in history),history


def test_launch_does_not_treat_a_lot_expiring_today_as_available(client):
    login(client);day=now().date()
    with Session(app.state.engine) as db:
        sku=SKU(tenant_id='demo',code='LAUNCH-EXPIRY',name='Launch product',category='Тест',stock=10,cost=10,price=20,status='active')
        supplier=Supplier(tenant_id='demo',name='Launch supplier',country='RU',language='Русский',status='active',lead_days=1,moq=1,pack_size=1)
        db.add_all([sku,supplier]);db.flush()
        order=PurchaseOrder(tenant_id='demo',sku_id=sku.id,supplier_id=supplier.id,quantity=10,unit_cost=10,status='received',expected_on=day)
        db.add(order);db.flush()
        db.add_all([Receipt(tenant_id='demo',order_id=order.id,received=10,defective=0,remaining=10,expires_on=day,lot='EXPIRING-TODAY',note='Synthetic evidence'),
            FoodSpecification(tenant_id='demo',sku_id=sku.id,facts_confirmed=True,source_note='Synthetic protocol'),
            QualityDocument(tenant_id='demo',sku_id=sku.id,kind='declaration',number='LAUNCH-DOC',valid_from=day-timedelta(days=1),valid_until=day+timedelta(days=365),file_ref='synthetic')])
        dossier=DevelopmentDossier(tenant_id='demo',title='Launch expiry review',creator='synthetic',owner='Продакт',request_key=str(uuid4()),
            sku_id=sku.id,supplier_id=supplier.id,order_id=order.id,stage='receipt',specification='Synthetic launch specification',economics=[])
        db.add(dossier);db.flush();dossier.decisions={'source_hash':development.evidence(db,dossier)[-1]};db.commit();identity=dossier.id
    response=client.get('/v2/development/'+identity);assert response.status_code==200,response.text
    assert response.json()['blocker'] is not None,response.json()


def test_recently_closed_old_tasks_are_included_in_workload_totals(client):
    at=now()
    with Session(app.state.engine) as db:
        db.execute(delete(Task).where(Task.tenant_id=='demo'))
        task=Task(tenant_id='demo',title='Old task closed yesterday',role='buyer',source='review.old',due_at=at,
            created_at=at-timedelta(days=30))
        db.add(task);record_created(db,task,mode='manual',source_kind='review.created',actor='synthetic',at=at-timedelta(days=30))
        change_status(db,task,1,'done',mode='manual',source_kind='review.completed',actor='synthetic',at=at-timedelta(days=1));db.commit()
    login(client);response=client.get('/v2/team/workload');assert response.status_code==200,response.text
    data=response.json()
    assert sum(day['closed'] for day in data['daily'])==1
    assert data['total']['closed_by_people']==1,data
    assert len(data['roles'])==1 and len(data['sources'])==1


def test_even_sized_workload_sample_uses_the_middle_pair():
    assert workload_v2.median([1,3])==2
