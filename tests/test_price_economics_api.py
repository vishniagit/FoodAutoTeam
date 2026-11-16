from decimal import Decimal
import json
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.security import actor
from apps.api.models import SKU
from apps.api.workspace_models import ProductPolicy
from apps.api.price_economics_models import PriceEconomicsPolicy,PriceRecommendationEvidence
from apps.api.change_models import PriceChange
from apps.api.services.change_reviews import require_external_economics
from test_api import client,login


def setup(client):
    login(client)
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'));sku.price=Decimal('100');sku.cost=Decimal('65')
        policy=db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id=='demo',ProductPolicy.sku_id==sku.id))
        if policy is None:policy=ProductPolicy(tenant_id='demo',sku_id=sku.id);db.add(policy)
        policy.price_floor=Decimal('80');policy.price_ceiling=Decimal('200');policy.min_margin_pct=Decimal('20');policy.max_price_step_pct=Decimal('10')
        db.commit();return sku.id


def settings(**changes):
    return {'version':0,'enabled':True,'fees_pct':'10.0000','ad_pct':'5.0000','logistics_per_unit':'0.00','fee_source_ref':'Manual fees','ad_source_ref':'Manual ads','logistics_source_ref':'Manual logistics','cost_source_ref':'Registered SKU cost','effective_from':'2020-01-01',**changes}


def enable(client,sku):
    response=client.put(f'/price-economics/{sku}/wb/policy',json=settings())
    assert response.status_code==200,response.text
    return response.json()


def recorded(client,sku,target='110.00'):
    path=f'/price-economics/{sku}/wb'
    result=client.post(path+'/preview',json={'target_price':target})
    assert result.status_code==200,result.text
    value=result.json()
    result=client.post(path+'/record',json={'policy_version':1,'preview_hash':value['preview_hash'],'target_price':target})
    assert result.status_code==201,result.text
    return result.json()


def change(client,evidence,key='economics-change-1'):
    result=client.post(f"/price-economics/evidence/{evidence['id']}/price-change",json={'title':'Manual price review','source_note':'Reviewed exact target economics','idempotency_key':key})
    assert result.status_code==201,result.text
    return result.json()


def independent_review(call):
    previous = app.dependency_overrides.get(actor)
    app.dependency_overrides[actor] = lambda: {'id': 'second-reviewer', 'tenant_id': 'demo', 'roles': ['head'], 'demo': False}
    try:
        return call()
    finally:
        if previous is None: app.dependency_overrides.pop(actor, None)
        else: app.dependency_overrides[actor] = previous


def approve(client,row):
    return independent_review(lambda: client.patch(f"/change-reviews/price_change/{row['id']}",json={'version':row['version'],'action':'approve','reason':'Manual economic review'}))


def test_fresh_exact_binding_stays_pending_and_never_applies(client):
    sku=setup(client)
    assert client.get(f'/price-economics/{sku}/wb/policy').json()['configured'] is False
    enable(client,sku);evidence=recorded(client,sku)
    row=change(client,evidence)
    assert row['status']=='draft' and row['margin_verified'] and row['economics_evidence_id']==evidence['id']
    assert row['source_snapshot']['economics_binding']['target_price']=='110.00'
    assert 'registered_cost' not in json.dumps(row)
    assert approve(client,row).status_code==200
    with Session(app.state.engine) as db:
        assert db.get(SKU,sku).price==Decimal('100')
        assert require_external_economics(db,db.get(PriceChange,row['id']))['evidence_id']==evidence['id']
    history=client.get(f'/price-economics/{sku}/wb/history?limit=1')
    assert history.headers['cache-control']=='no-store' and len(history.json()['items'])==1
    assert 'source_snapshot' not in history.json()['items'][0]


@pytest.mark.parametrize('mutation',['cost','min_margin','fees','business_date'])
def test_changed_financial_basis_blocks_review_without_mutating_draft(client,mutation,monkeypatch):
    sku=setup(client);enable(client,sku);row=change(client,recorded(client,sku))
    with Session(app.state.engine) as db:
        if mutation=='cost':db.get(SKU,sku).cost=Decimal('66')
        elif mutation=='min_margin':db.scalar(select(ProductPolicy).where(ProductPolicy.sku_id==sku)).min_margin_pct=Decimal('21')
        elif mutation=='fees':db.scalar(select(PriceEconomicsPolicy)).fees_pct=Decimal('11')
        else:
            from datetime import timedelta
            from apps.api.services import price_economics
            original=price_economics.now()
            monkeypatch.setattr(price_economics,'now',lambda:original+timedelta(days=1))
        db.commit()
    assert approve(client,row).status_code==409
    history=client.get(f"/price-economics/evidence/{row['economics_evidence_id']}").json()
    assert history['source_current'] is False
    with Session(app.state.engine) as db:
        saved=db.get(PriceChange,row['id']);assert saved.status=='draft' and saved.version==1


def test_enabled_policy_blocks_legacy_but_preserves_historical_replay(client):
    sku=setup(client)
    body={'title':'Legacy price','sku_id':sku,'system':'wb','amount':'110.00','source_note':'Legacy manual source','idempotency_key':'legacy-economics-1'}
    row=client.post('/change-reviews/price_change',json=body).json()
    assert not row['margin_verified']
    enable(client,sku)
    replay=client.post('/change-reviews/price_change',json=body)
    assert replay.json()['unchanged'] and not replay.json()['source_current']
    assert approve(client,row).status_code==409
    assert client.post('/change-reviews/price_change',json={**body,'idempotency_key':'missing-evidence-2'}).status_code==409
    with Session(app.state.engine) as db:
        with pytest.raises(HTTPException):require_external_economics(db,db.get(PriceChange,row['id']))


def test_target_below_margin_cannot_bind_and_nonfinancial_role_never_sees_sources(client):
    sku=setup(client);enable(client,sku)
    preview=client.post(f'/price-economics/{sku}/wb/preview',json={'target_price':'99.99'}).json()
    assert preview['result']['reason']=='requested_price_below_minimum_margin'
    evidence=recorded(client,sku);row=change(client,evidence)
    body={'title':'Wrong exact target','sku_id':sku,'system':'wb','amount':'109.99','source_note':'Manual source','idempotency_key':'wrong-exact-target-1','economics_evidence_id':evidence['id']}
    assert client.post('/change-reviews/price_change',json=body).status_code==422
    login(client,'marketplace_manager')
    assert client.get(f"/price-economics/evidence/{evidence['id']}").status_code==403
    assert client.post('/change-reviews/price_change',json=body).status_code==403
    listed=client.get('/change-reviews/price_change').json()
    assert listed[0]['id']==row['id']
    binding=listed[0]['source_snapshot']['economics_binding']
    assert binding['evidence_id']==evidence['id'] and 'source_hash' not in binding and 'preview_hash' not in binding
    assert all(secret not in json.dumps(listed) for secret in ('registered_cost','fees_pct','ad_pct','min_margin_pct','cost_source_ref'))


def test_reverse_requires_exact_fresh_baseline_evidence(client):
    sku=setup(client);enable(client,sku);row=change(client,recorded(client,sku));saved=approve(client,row).json()
    path=f"/change-reviews/price_change/{row['id']}/reverse-preview"
    body={'version':saved['version'],'source_note':'Return baseline with reviewed economics','idempotency_key':'reverse-economics-1'}
    assert client.post(path,json=body).status_code==409
    baseline=recorded(client,sku,'100.00')
    response=client.post(path,json={**body,'economics_evidence_id':baseline['id']})
    assert response.status_code==201,response.text
    assert response.json()['after']=={'price':'100.00'} and response.json()['margin_verified']
    assert approve(client,response.json()).status_code==200


def test_economics_binding_never_bypasses_unified_approval_route(client):
    sku=setup(client);enable(client,sku)
    cfg={'version':0,'enabled':True,'roles':['head']}
    assert client.put('/approval-policies/price_change',json=cfg).status_code==200
    row=change(client,recorded(client,sku))
    assert approve(client,row).status_code==409
    template=next(item for item in client.get('/approval-templates').json() if item['roles']==['head'])
    review=client.post('/approvals',json={'title':'Review exact target economics','template_id':template['id'],'object_type':'price_change','object_id':row['id'],'object_version':row['version']})
    assert review.status_code==201,review.text
    decision=independent_review(lambda: client.post(f"/approvals/{review.json()['id']}/decision",json={'version':review.json()['version'],'decision':'approve'}))
    assert decision.status_code==200,decision.text
    assert approve(client,row).status_code==200


def test_foreign_evidence_and_policy_assignment_are_hidden(client):
    sku=setup(client);enable(client,sku);evidence=recorded(client,sku)
    from apps.api.security import actor
    app.dependency_overrides[actor]=lambda:{'id':'foreign','tenant_id':'foreign','roles':['head']}
    assert client.get(f"/price-economics/evidence/{evidence['id']}").status_code==404
    assert client.get(f'/price-economics/{sku}/wb/policy').status_code==404
    assert client.put(f'/price-economics/{sku}/wb/policy',json=settings()).status_code==404


def test_legacy_and_approval_snapshots_redact_nested_financial_fields(client):
    sku=setup(client)
    body={'title':'Legacy snapshot privacy','sku_id':sku,'system':'wb','amount':'110.00','source_note':'Synthetic historical source','idempotency_key':'legacy-private-snapshot-1'}
    row=client.post('/change-reviews/price_change',json=body).json()
    template=next(item for item in client.get('/approval-templates').json() if item['roles']==['head'])
    review=client.post('/approvals',json={'title':'Privacy historical review','template_id':template['id'],'object_type':'price_change','object_id':row['id'],'object_version':1}).json()
    from apps.api.models import Approval
    with Session(app.state.engine) as db:
        change=db.get(PriceChange,row['id'])
        private={**change.source_snapshot,'cost':'65.00','rates':{'fees_pct':'10.00','secret_note':'PRIVATE_FINANCIAL_SOURCE'}}
        change.source_snapshot=private
        saved=db.get(Approval,review['id']);saved.snapshot={**saved.snapshot,'source_snapshot':private,'limits_snapshot':{**saved.snapshot['limits_snapshot'],'min_margin_pct':'20'}}
        db.commit()
    login(client,'marketplace_manager')
    outputs=[client.get('/change-reviews/price_change').json(),client.get('/approvals').json()]
    for output in outputs:
        serialized=json.dumps(output)
        assert all(secret not in serialized for secret in ('PRIVATE_FINANCIAL_SOURCE','fees_pct','min_margin_pct','"cost"'))


@pytest.mark.parametrize('action',['create','approve','reverse'])
@pytest.mark.parametrize('mutation',['cost','policy'])
def test_sqlite_serializes_source_writer_before_price_binding_and_gate(client,monkeypatch,action,mutation):
    import sqlite3
    from apps.api.domains import change_reviews as domain
    sku=setup(client);enable(client,sku)
    chosen=recorded(client,sku)
    row=None
    if action!='create':row=change(client,chosen)
    if action=='reverse':row=approve(client,row).json();chosen=recorded(client,sku,'100.00')
    if action=='approve':
        assert client.put('/approval-policies/price_change',json={'version':0,'enabled':True,'roles':['head']}).status_code==200
        template=next(item for item in client.get('/approval-templates').json() if item['roles']==['head'])
        review=client.post('/approvals',json={'title':'Atomic source review','template_id':template['id'],'object_type':'price_change','object_id':row['id'],'object_version':1}).json()
        assert independent_review(lambda: client.post(f"/approvals/{review['id']}/decision",json={'version':review['version'],'decision':'approve'})).status_code==200
    calls=[]
    def independent_writer():
        with sqlite3.connect(app.state.engine.url.database,timeout=0) as connection:
            sql="UPDATE skus SET cost='66.00' WHERE id=?" if mutation=='cost' else "UPDATE price_economics_policies SET fees_pct='11.00' WHERE sku_id=?"
            with pytest.raises(sqlite3.OperationalError,match='locked'):connection.execute(sql,(sku,))
            calls.append(True)
    if action=='approve':
        original=domain.consume_gate
        def gated(*args,**kwargs):independent_writer();return original(*args,**kwargs)
        monkeypatch.setattr(domain,'consume_gate',gated)
        response=approve(client,row)
        assert response.status_code==200,response.text
        from apps.api.approval_policy_models import ApprovalExecution
        with Session(app.state.engine) as db:
            assert db.scalar(select(ApprovalExecution).where(ApprovalExecution.approval_id==review['id'])) is not None
    else:
        original=domain.economics_binding
        def bound(*args,**kwargs):independent_writer();return original(*args,**kwargs)
        monkeypatch.setattr(domain,'economics_binding',bound)
        if action=='create':response=client.post(f"/price-economics/evidence/{chosen['id']}/price-change",json={'title':'Serialized price','source_note':'Synthetic concurrency check','idempotency_key':'serialized-price-create-1'})
        else:response=client.post(f"/change-reviews/price_change/{row['id']}/reverse-preview",json={'version':row['version'],'source_note':'Serialized reverse','idempotency_key':'serialized-price-reverse-1','economics_evidence_id':chosen['id']})
        assert response.status_code==201,response.text
    assert calls==[True]
    saved=response.json()
    # Writer can proceed after business commit, and the existing record becomes stale.
    with sqlite3.connect(app.state.engine.url.database,timeout=0) as connection:
        if mutation=='cost':connection.execute("UPDATE skus SET cost='66.00' WHERE id=?",(sku,))
        else:connection.execute("UPDATE price_economics_policies SET fees_pct='11.00' WHERE sku_id=?",(sku,))
    assert not next(item for item in client.get('/change-reviews/price_change').json() if item['id']==saved['id'])['source_current']
