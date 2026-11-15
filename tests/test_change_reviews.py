from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Task, Approval
from apps.api.approval_policy_models import ApprovalExecution, ApprovalPolicy, ApprovalPolicyBinding
from apps.api.workspace_models import ProductPolicy, ExternalChange, Idea
from apps.api.services.approval_gates import requirements, binding_current
from apps.api.services.approval_objects import snapshot
from apps.api.change_models import PriceChange, AdvertisingChange
from apps.api.security import actor
from test_api import client,login


def setup(client):
    login(client)
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'));sku.price=Decimal('100.00')
        policy=db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id=='demo',ProductPolicy.sku_id==sku.id))
        if policy is None:
            policy=ProductPolicy(tenant_id='demo',sku_id=sku.id,price_floor=Decimal('50'),price_ceiling=Decimal('500'));db.add(policy)
        else:policy.price_floor=Decimal('50');policy.price_ceiling=Decimal('500')
        policy.max_price_step_pct=Decimal('10');db.commit()
        return sku.id


def body(sku,**extra):
    return {'title':'Изменение цены','sku_id':sku,'system':'wb','amount':'110.00','source_note':'Решение команды по цене',
        'idempotency_key':'change-review-test-1',**extra}


def ads_policy(sku,**extra):
    return {'version':0,'sku_id':sku,'system':'wb','campaign':'Кампания товара','baseline_budget':'100.00',
        'budget_ceiling':'500.00','source_note':'Ручной снимок бюджета кабинета',**extra}


def create(client,kind,values):
    response=client.post('/change-reviews/'+kind,json=values)
    assert response.status_code==201,response.text
    return response.json()


def approve(client,kind,row,**extra):
    previous=app.dependency_overrides.get(actor)
    if kind=='price_change' and previous is None:
        me=client.get('/v3/me').json()
        app.dependency_overrides[actor]=lambda:{'id':'independent-price-reviewer','roles':me['roles'],'tenant_id':me['tenant_id'],'demo':True}
    try:
        return client.patch(f"/change-reviews/{kind}/{row['id']}",json={'version':row['version'],'action':'approve','reason':'Проверено командой',**extra})
    finally:
        if previous is None:app.dependency_overrides.pop(actor,None)
        else:app.dependency_overrides[actor]=previous


def test_price_precision_idempotency_and_no_application(client):
    sku=setup(client);values=body(sku,amount='110.01');row=create(client,'price_change',values)
    assert row['before']=={'price':'100.00'} and row['after']=={'price':'110.01'}
    assert Decimal(row['change_pct'])==Decimal('10.01')
    duplicate=client.post('/change-reviews/price_change',json=values)
    assert duplicate.json()['id']==row['id'] and duplicate.json()['unchanged']
    assert client.post('/change-reviews/price_change',json={**values,'amount':'111'}).status_code==409
    saved=approve(client,'price_change',row)
    assert saved.status_code==200 and saved.json()['status']=='approved'
    assert saved.json()['external_writes']==0 and not saved.json()['applied'] and not saved.json()['margin_verified']
    assert approve(client,'price_change',row).status_code==422
    with Session(app.state.engine) as db:
        assert db.get(SKU,sku).price==Decimal('100.00')
        assert len(db.scalars(select(PriceChange)).all())==1
        tasks=db.scalars(select(Task).where(Task.source=='price_change_approve',Task.object_ref==row['id'])).all()
        assert len(tasks)==1 and tasks[0].status=='done'


@pytest.mark.parametrize('amount',['0','49.99','500.01','NaN','Infinity','100.001','-1'])
def test_invalid_price_atomic(client,amount):
    sku=setup(client)
    assert client.post('/change-reviews/price_change',json=body(sku,amount=amount)).status_code==422
    with Session(app.state.engine) as db:assert db.scalars(select(PriceChange)).all()==[]


@pytest.mark.parametrize('source_change',['sku_version','sku_price','price_limit'])
def test_changed_sources_invalidate_without_version_change(client,source_change):
    sku=setup(client);row=create(client,'price_change',body(sku))
    with Session(app.state.engine) as db:
        if source_change=='sku_version':db.get(SKU,sku).version+=1
        elif source_change=='sku_price':db.get(SKU,sku).price=Decimal('101')
        else:db.scalar(select(ProductPolicy).where(ProductPolicy.sku_id==sku,ProductPolicy.tenant_id=='demo')).price_ceiling=Decimal('499')
        db.commit()
    report=client.get('/change-reviews/price_change').json()[0]
    assert not report['source_current']
    assert approve(client,'price_change',row).status_code==409
    with Session(app.state.engine) as db:assert db.get(PriceChange,row['id']).version==1


def test_link_legacy_preview_preserves_original(client):
    sku=setup(client)
    legacy=client.post('/sales/price-preview',json={'sku_id':sku,'system':'wb','price':'110.00','idempotency_key':'legacy-price-preview-1'}).json()
    row=create(client,'price_change',body(sku,external_change_id=legacy['id']))
    assert row['external_change_id']==legacy['id']
    assert approve(client,'price_change',row).status_code==200
    with Session(app.state.engine) as db:
        original=db.get(ExternalChange,legacy['id']);assert original.after=={'price':'110.00'} and original.status=='preview'
    assert client.post('/change-reviews/price_change',json=body(sku,amount='111',external_change_id=legacy['id'],idempotency_key='legacy-link-wrong-1')).status_code==409


def test_reverse_hypothetical_is_reviewed_and_does_not_apply(client):
    sku=setup(client);row=create(client,'price_change',body(sku));saved=approve(client,'price_change',row).json()
    path=f"/change-reviews/price_change/{row['id']}/reverse-preview"
    reverse_body={'version':saved['version'],'idempotency_key':'reverse-price-review-1','source_note':'Описать возврат исходной цены'}
    reverse=client.post(path,json=reverse_body)
    assert reverse.status_code==201,reverse.text
    rev=reverse.json();assert rev['before']=={'price':'110.00'} and rev['after']=={'price':'100.00'}
    assert rev['rollback_of']==row['id'] and rev['status']=='draft'
    assert client.post(path,json=reverse_body).json()['id']==rev['id']
    assert approve(client,'price_change',rev).status_code==200
    with Session(app.state.engine) as db:assert db.get(SKU,sku).price==Decimal('100.00')
    assert client.post(f"/change-reviews/price_change/{rev['id']}/reverse-preview",json={**reverse_body,'version':2,'idempotency_key':'reverse-of-reverse-1'}).status_code==422


def test_ad_limits_cas_zero_base_budget_and_ceiling(client):
    sku=setup(client);cfg=ads_policy(sku,baseline_budget='0')
    saved=client.put('/change-reviews/policies/advertising',json=cfg)
    assert saved.status_code==200,saved.text
    assert client.put('/change-reviews/policies/advertising',json=cfg).status_code==409
    values=body(sku,amount='100',campaign=cfg['campaign'])
    row=create(client,'advertising_change',values)
    assert row['change_pct'] is None and row['before']=={'daily_budget':'0.00'}
    assert approve(client,'advertising_change',row).status_code==200
    assert client.post('/change-reviews/advertising_change',json={**values,'amount':'500.01','idempotency_key':'ad-too-high-budget-1'}).status_code==422
    assert client.put('/change-reviews/policies/advertising',json={**cfg,'version':1,'budget_ceiling':'400'}).status_code==200
    assert not client.get('/change-reviews/advertising_change').json()[0]['source_current']


def test_ad_can_plan_budget_zero_without_external_pause(client):
    sku=setup(client);cfg=ads_policy(sku)
    assert client.put('/change-reviews/policies/advertising',json=cfg).status_code==200
    row=create(client,'advertising_change',body(sku,campaign=cfg['campaign'],amount='0'))
    assert row['after']=={'daily_budget':'0.00'} and Decimal(row['change_pct'])==100
    assert approve(client,'advertising_change',row).json()['external_writes']==0


def test_price_percent_gate_and_consumption(client):
    sku=setup(client)
    cfg={'version':0,'enabled':True,'roles':['product_manager'],'mode':'sequential','change_pct_threshold':'10',
        'threshold_roles':['head']}
    assert client.put('/approval-policies/price_change',json=cfg).status_code==200
    row=create(client,'price_change',body(sku,amount='110.01'))
    requirements=client.get(f"/approval-policies/price_change/objects/{row['id']}").json()
    assert requirements['threshold_triggered'] and requirements['required_roles']==['product_manager','head']
    boundary=create(client,'price_change',body(sku,idempotency_key='price-exact-threshold-1'))
    boundary_requirements=client.get(f"/approval-policies/price_change/objects/{boundary['id']}").json()
    assert not boundary_requirements['threshold_triggered'] and boundary_requirements['required_roles']==['product_manager']
    assert approve(client,'price_change',row).status_code==409
    route=client.post('/approval-templates',json={'name':'Цена с порогом','roles':['product_manager','head']}).json()
    approval=client.post('/approvals',json={'title':'Проверить цену','template_id':route['id'],'object_type':'price_change',
        'object_id':row['id'],'object_version':1})
    assert approval.status_code==201,approval.text
    review=approval.json()
    login(client,'product_manager')
    first=client.post('/approvals/'+review['id']+'/decision',json={'version':review['version'],'decision':'approve'})
    assert first.status_code==200,first.text
    login(client)
    app.dependency_overrides[actor]=lambda:{'id':'independent-price-reviewer','roles':['head'],'tenant_id':'demo','demo':True}
    second=client.post('/approvals/'+review['id']+'/decision',json={'version':first.json()['version'],'decision':'approve'})
    app.dependency_overrides.pop(actor)
    assert second.status_code==200,second.text
    assert approve(client,'price_change',row,version=2).status_code==409
    with Session(app.state.engine) as db:
        assert db.scalar(select(ApprovalExecution).where(ApprovalExecution.approval_id==review['id'])) is None
        assert db.get(PriceChange,row['id']).status=='draft'
    assert approve(client,'price_change',row).status_code==200
    result=next(a for a in client.get('/approvals').json() if a['id']==review['id'])
    assert result['execution']['action']=='approve_dry_run'


def test_sales_roles_and_tenant_isolation(client):
    sku=setup(client);row=create(client,'price_change',body(sku))
    login(client,'marketplace_manager')
    assert client.get('/change-reviews/price_change').status_code==200
    assert approve(client,'price_change',row).status_code==403
    assert client.put('/change-reviews/policies/advertising',json=ads_policy(sku)).status_code==403
    login(client,'viewer')
    assert client.get('/change-reviews/price_change').status_code==200
    assert client.post('/change-reviews/price_change',json=body(sku)).status_code==403
    login(client,'designer')
    assert client.get('/change-reviews/price_change').status_code==403
    app.dependency_overrides[actor]=lambda:{'id':'foreign','tenant_id':'foreign','roles':['head']}
    assert client.get('/change-reviews/price_change').json()==[]
    assert approve(client,'price_change',row).status_code==404
    assert client.post('/change-reviews/price_change',json=body(sku)).status_code==404


def test_review_deadline_uses_configured_workday_length(client):
    sku=setup(client)
    calendar=client.get('/business-calendar').json()
    calendar.update(workweek=[0],start_minute=540,end_minute=541)
    assert client.put('/business-calendar',json=calendar).status_code==200
    response=client.post('/change-reviews/price_change',json=body(sku))
    assert response.status_code==201,response.text
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(PriceChange)).all())==1
        task=db.scalar(select(Task).where(Task.source=='price_change_approve'))
        assert task.sla_snapshot['work_minutes']==1
        assert task.sla_snapshot['basis']=='business_minutes'


@pytest.mark.parametrize('amount,triggered',[('110.00',False),('110.01',True),('90.00',False),('89.99',True)])
def test_threshold_boundary_both_directions(client,amount,triggered):
    sku=setup(client)
    cfg={'version':0,'enabled':True,'roles':['product_manager'],'change_pct_threshold':'10','threshold_roles':['head']}
    assert client.put('/approval-policies/price_change',json=cfg).status_code==200
    row=create(client,'price_change',body(sku,amount=amount))
    needed=client.get(f"/approval-policies/price_change/objects/{row['id']}").json()
    assert needed['threshold_triggered'] is triggered
    assert needed['required_roles']==(['product_manager','head'] if triggered else ['product_manager'])


def test_zero_ad_baseline_requires_extra_route_without_division(client):
    sku=setup(client)
    assert client.put('/change-reviews/policies/advertising',json=ads_policy(sku,baseline_budget='0')).status_code==200
    cfg={'version':0,'enabled':True,'roles':['product_manager'],'change_pct_threshold':'10','threshold_roles':['head']}
    assert client.put('/approval-policies/advertising_change',json=cfg).status_code==200
    row=create(client,'advertising_change',body(sku,campaign='Кампания товара',amount='100'))
    needed=client.get(f"/approval-policies/advertising_change/objects/{row['id']}").json()
    assert needed['percentage'] is None and needed['threshold_triggered']
    assert needed['required_roles']==['product_manager','head']
    assert approve(client,'advertising_change',row).status_code==409
    with Session(app.state.engine) as db:assert db.get(AdvertisingChange,row['id']).status=='draft'


def test_old_policy_bindings_remain_current_when_new_threshold_unset(client):
    login(client)
    with Session(app.state.engine) as db:
        idea=Idea(tenant_id='demo',title='Старая идея',concept='Описание старой идеи',price=Decimal('100'),cost=Decimal('10'),
            fees_pct=Decimal('30'),min_margin_pct=Decimal('20'),components={})
        policy=ApprovalPolicy(tenant_id='demo',object_type='idea',enabled=True,roles=['head'],version=1)
        db.add_all([idea,policy]);db.flush();db.refresh(idea)
        review=Approval(tenant_id='demo',title='Согласование до v15',requester='demo:head',requester_roles=['head'],
            template_id='legacy-route',route=['head'],object_type='idea',object_id=idea.id,object_version=idea.version,
            snapshot=snapshot('idea',idea))
        db.add(review);db.flush()
        required=requirements(db,'demo','idea',idea)
        old_shape={key:value for key,value in required.items() if key not in {'change_pct_threshold','percentage'}}
        db.add(ApprovalPolicyBinding(tenant_id='demo',approval_id=review.id,policy_version=1,requirements=old_shape))
        db.commit()
        assert binding_current(db,review,idea)
        policy.version=2;db.commit()
        assert not binding_current(db,review,idea)
