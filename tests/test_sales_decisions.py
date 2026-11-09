"""Decision source identity, exact money, role isolation and observed outcomes."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from test_api import client, login

from apps.api.main import app
from apps.api.models import SKU, Task, now
from apps.api.calculation_models import CalculationRecord as Record
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job
from apps.api.opex_models import CashPolicy
from apps.api.workspace_v2_models import WorkspaceSignalRule
from apps.api.security import actor
from apps.api.services import sales_decision_metrics as metrics

ROOT = '/v2/sales/decisions'
DAY = date(2026,11,3)
SINCE, UNTIL = DAY-timedelta(days=15), DAY-timedelta(days=9)


@pytest.fixture
def commercial(client, monkeypatch):
    monkeypatch.setattr(metrics, 'today', lambda: DAY)
    login(client)
    with Session(app.state.engine) as db:
        sku = SKU(tenant_id='demo', code='DECISION-1', name='Товар для решений', category='Тест', stock=0, cost=100, price=0, channels=['WB'], status='active')
        db.add(sku);db.flush();offers=[]
        for n in (1,2):
            account = Account(tenant_id='demo',provider='wb',account_key='decision-'+str(n),label='Кабинет '+str(n),secret_ref='synthetic')
            db.add(account);db.flush()
            offer = Offer(tenant_id='demo',account_id=account.id,external_sku='123',article=sku.code,name=sku.name,sku_id=sku.id,unit_factor=2 if n==1 else 1,confirmed_by='synthetic')
            db.add(offer);db.flush();offers.append(offer.id)
            for start,end,sale,returns,spend in [(SINCE,UNTIL,'1000','100','300.35'),(DAY-timedelta(days=7),DAY-timedelta(days=1),'1500','100','200.10')]:
                for kind in ('sales','ads','finance'):
                    job=Job(tenant_id='demo',account_id=account.id,stream_id='synthetic',kind=kind,since=start,until=end,status='done',next_attempt_at=now())
                    db.add(job);db.flush()
                    if kind=='sales':
                        for category,amount,quantity in [('sale',sale,10),('return',returns,1)]:
                            db.add(Fact(tenant_id='demo',account_id=account.id,kind=kind,source_id=category+str(start),external_sku='123',day=start,
                                category=category,amount=Decimal(amount)*n,quantity=quantity,raw={},payload_hash='a'*64,job_id=job.id))
                    elif kind=='ads':
                        db.add(Fact(tenant_id='demo',account_id=account.id,kind=kind,source_id='ads'+str(start),external_sku='123',day=start,
                            category='42',amount=Decimal(spend)*n,quantity=0,raw={},payload_hash='b'*64,job_id=job.id))
                    else:
                        raw={'nmId':123,'docTypeName':'Продажа','sellerOperName':'Продажа','quantity':1,'retailPriceWithDisc':'1000',
                            'forPay':'700','deliveryService':'80','deduction':'100','bonusTypeName':'WB Продвижение'}
                        db.add(Fact(tenant_id='demo',account_id=account.id,kind=kind,source_id='finance'+str(start),external_sku='123',day=start,
                            category='sale',amount=None,quantity=1,raw=raw,payload_hash='c'*64,job_id=job.id))
            db.add(Fact(tenant_id='demo',account_id=account.id,kind='stocks',source_id='stock',external_sku='123',day=DAY,
                category='quantity',amount=None,quantity=0,raw={},payload_hash='d'*64,job_id='synthetic'))
        db.add(CashPolicy(tenant_id='demo',ads_source='marketplace'))
        rule=db.scalar(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id=='demo',WorkspaceSignalRule.code=='S5'))
        if rule is None:
            rule=WorkspaceSignalRule(tenant_id='demo',code='S5',mode='observe',config={});db.add(rule)
        rule.config={'drr':15,'min_spend':100}
        db.commit()
        return sku.id,offers


def observed(client):
    response=client.get(ROOT,params={'since':str(SINCE),'until':str(UNTIL)})
    assert response.status_code==200,response.text
    return response.json()['items']


def create_body(item, **changes):
    return {'request_key':str(uuid4()),'offer_id':item['offer_id'],'kind':'ads','since':str(SINCE),'until':str(UNTIL),
        'source_hash':item['source_hash'],'note':'Пересмотреть кампанию и зафиксировать условия','due_on':str(DAY+timedelta(days=3)),
        'expected_profit_delta':'150.25',**changes}


def create_action(client, **changes):
    body=create_body(observed(client)[0],**changes)
    response=client.post(ROOT+'/actions',json=body)
    assert response.status_code==201,response.text
    return response.json(),body


def event_body(action, operation='implemented', **changes):
    return {'request_key':str(uuid4()),'revision':action['revision'],'action':operation,'note':'Проверено по источнику',
        'source_ref':'synthetic evidence 123','implemented_on':str(DAY-timedelta(days=8)) if operation=='implemented' else None,**changes}


def test_offer_account_identity_returns_and_exact_ad_spend(client,commercial):
    sku,offers=commercial
    rows={r['offer_id']:r for r in observed(client)}
    assert set(rows)==set(offers)
    first,second=rows[offers[0]],rows[offers[1]]
    assert first['external_sku']==second['external_sku']=='123' and first['account']!=second['account']
    assert first['observation']['net_revenue']=='900.00' and first['observation']['net_units']==9
    assert first['observation']['ad_spend']=='300.35' and second['observation']['ad_spend']=='600.70'
    assert first['observation']['drr']=='33.4'
    assert {s['kind'] for s in first['suggestions']}=={'ads','supply'}


def test_profit_uses_finance_ledger_without_deducting_performance_spend_again(client,commercial):
    _,offers=commercial
    item=next(i for i in observed(client) if i['offer_id']==offers[0])
    assert item['financial']['complete'] and item['financial']['profit']=='320.00'
    assert item['financial']['revenue']=='1000.00' and item['observation']['net_revenue']=='900.00'


def test_incomplete_ads_are_unknown_and_cannot_back_an_ad_decision(client,commercial):
    _,offers=commercial
    with Session(app.state.engine) as db:
        account=db.get(Offer,offers[0]).account_id
        for job in db.scalars(select(Job).where(Job.account_id==account,Job.kind=='ads')):job.status='failed'
        db.commit()
    item=next(i for i in observed(client) if i['offer_id']==offers[0])
    assert not item['observation']['ads_complete'] and item['observation']['drr'] is None
    assert not any(s['kind']=='ads' for s in item['suggestions'])
    assert client.post(ROOT+'/actions',json=create_body(item)).status_code==422


def test_creation_is_idempotent_and_another_active_decision_is_rejected(client,commercial):
    action,body=create_action(client)
    again=client.post(ROOT+'/actions',json=body)
    assert again.status_code==201 and again.json()['id']==action['id'] and again.json()['unchanged']
    changed={**body,'note':'Другое содержание'}
    assert client.post(ROOT+'/actions',json=changed).status_code==409
    assert client.post(ROOT+'/actions',json={**body,'request_key':str(uuid4())}).status_code==409
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind=='sales_action'))==1
        task=db.get(Task,action['task_id'])
        assert task.checklist[0]['label']==body['note']
    assert client.get('/v2/tasks/'+action['task_id']).status_code==200


def test_changed_sources_never_save_a_stale_baseline(client,commercial):
    item=observed(client)[0];body=create_body(item)
    with Session(app.state.engine) as db:
        offer=db.get(Offer,item['offer_id']);offer.version+=1;db.commit()
    assert client.post(ROOT+'/actions',json=body).status_code==409
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(Record).where(Record.kind=='sales_action'))==0


def test_implementation_and_equal_length_result_are_frozen(client,commercial):
    action,_=create_action(client)
    request=event_body(action)
    response=client.post(ROOT+'/actions/'+action['id']+'/events',json=request)
    assert response.status_code==200,response.text
    current=response.json();assert current['revision']==2 and current['status']=='implemented'
    assert client.post(ROOT+'/actions/'+action['id']+'/events',json=request).json()['unchanged']
    detail=client.get(ROOT+'/actions/'+action['id']).json();assessment=detail['assessment']
    assert assessment['ready'] and assessment['since']==str(DAY-timedelta(days=7)) and assessment['until']==str(DAY-timedelta(days=1))
    assert assessment['delta']['net_revenue'] in {'500.00','1000.00'}
    assert assessment['delta']['ad_spend'] in {'-100.25','-200.50'}
    assert assessment['delta']['financial']['profit']=='0.00'
    request=event_body(current,'evaluate',preview_hash=assessment['preview_hash'])
    final=client.post(ROOT+'/actions/'+action['id']+'/events',json=request)
    assert final.status_code==200,final.text
    assert final.json()['status']=='evaluated' and final.json()['result']['ready']
    with Session(app.state.engine) as db:
        assert db.get(Task,action['task_id']).status=='done'
        count=db.scalar(select(func.count()).select_from(Record).where(Record.kind.in_(['sales_action','sales_action_event'])))
        assert count==3
    assert client.post(ROOT+'/actions/'+action['id']+'/events',json=request).json()['unchanged']


def test_future_window_cannot_be_evaluated_and_revision_is_not_replaced(client,commercial):
    action,_=create_action(client)
    request=event_body(action,implemented_on=str(DAY))
    response=client.post(ROOT+'/actions/'+action['id']+'/events',json=request)
    assert response.status_code==200,response.text
    assert not client.get(ROOT+'/actions/'+action['id']).json()['assessment']['ready']
    assert client.post(ROOT+'/actions/'+action['id']+'/events',json=event_body(action,'cancel')).status_code==409
    current=response.json()
    assert client.post(ROOT+'/actions/'+action['id']+'/events',json=event_body(current,'evaluate',preview_hash='f'*64)).status_code==422


def test_changed_result_requires_a_new_comparison(client,commercial):
    action,_=create_action(client)
    current=client.post(ROOT+'/actions/'+action['id']+'/events',json=event_body(action)).json()
    assessment=client.get(ROOT+'/actions/'+action['id']).json()['assessment']
    with Session(app.state.engine) as db:
        offer=db.get(Offer,action['offer_id'])
        fact=db.scalar(select(Fact).where(Fact.account_id==offer.account_id,Fact.kind=='sales',Fact.category=='sale',Fact.day>SINCE))
        fact.amount+=1;fact.revision+=1;db.commit()
    response=client.post(ROOT+'/actions/'+action['id']+'/events',json=event_body(current,'evaluate',preview_hash=assessment['preview_hash']))
    assert response.status_code==409,response.text


def test_sales_roles_do_not_receive_financial_baselines_or_results(client,commercial):
    action,_=create_action(client)
    login(client,'marketplace_manager')
    assert all('financial' not in row for row in observed(client))
    detail=client.get(ROOT+'/actions/'+action['id']).json()
    assert 'financial' not in detail['baseline']
    assert 'financial' not in client.get(ROOT+'/actions').json()['items'][0]['baseline']
    login(client,'logistician');assert client.get(ROOT).status_code==403
    login(client,'viewer');assert client.post(ROOT+'/actions',json=create_body({'offer_id':'x','source_hash':'f'*64})).status_code==403


def test_other_tenant_cannot_read_or_transition_a_decision(client,commercial):
    action,_=create_action(client)
    app.dependency_overrides[actor]=lambda:{'id':'foreign-user','tenant_id':'foreign','roles':['head'],'demo':False}
    assert client.get(ROOT+'/actions').json()['items']==[]
    assert client.get(ROOT+'/actions/'+action['id']).status_code==404
    assert client.post(ROOT+'/actions/'+action['id']+'/events',json=event_body(action)).status_code==404


def test_immutable_history_and_cancellation(client,commercial):
    action,_=create_action(client)
    response=client.post(ROOT+'/actions/'+action['id']+'/events',json=event_body(action,'cancel'))
    assert response.status_code==200 and response.json()['status']=='cancelled'
    with app.state.engine.begin() as conn:
        with pytest.raises(Exception,match='append-only'):
            conn.execute(text('DELETE FROM calculation_records WHERE id=:id'),{'id':action['id']})


@pytest.mark.parametrize('patch',[{'expected_profit_delta':1.2},{'due_on':'2000-01-01'},{'since':str(DAY)},{'note':'  '},{'kind':'external_send'}])
def test_invalid_action_inputs_never_create_records(client,commercial,patch):
    response=client.post(ROOT+'/actions',json=create_body(observed(client)[0],**patch))
    assert response.status_code==422,response.text
