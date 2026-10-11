from datetime import date, timedelta
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Audit
from apps.api.workspace_models import ContentCard
from apps.api.experiment_models import ContentExperiment
from apps.api.security import actor
from test_api import client,login


def setup(client,**extra):
    login(client)
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'));sku.status='active'
        a=ContentCard(tenant_id='demo',sku_id=sku.id,channel='WB',title='Вариант первый',description='Описание первое',facts={},status='approved')
        b=ContentCard(tenant_id='demo',sku_id=sku.id,channel='WB',title='Вариант второй',description='Описание второе',facts={},status='approved')
        db.add_all([a,b]);db.commit()
        return {'title':'Ручное сравнение','card_a_id':a.id,'card_b_id':b.id,'period_start':'2025-01-01',
            'period_end':'2025-01-07','minimum_impressions':100,'idempotency_key':'experiment-test-1',**extra}


def create_running(client,body):
    created=client.post('/content-experiments',json=body)
    assert created.status_code==201,created.text
    row=created.json()
    started=client.patch('/content-experiments/'+row['id'],json={'version':1,'action':'start'})
    assert started.status_code==200,started.text
    return started.json()


def observation(version=2,**extra):
    return {'version':version,'period_start':'2025-01-01','period_end':'2025-01-07',
        'A':{'impressions':1000,'clicks':100,'orders':10},'B':{'impressions':1000,'clicks':120,'orders':12},
        'source_note':'Ручной отчёт кабинета','comparability_note':'Одинаковые даты, цены и рекламные условия',**extra}


def test_idempotency_overlap_and_cancel_release(client):
    body=setup(client)
    first=client.post('/content-experiments',json=body);assert first.status_code==201
    row=first.json()
    duplicate=client.post('/content-experiments',json=body)
    assert duplicate.json()['id']==row['id'] and duplicate.json()['unchanged']
    assert client.post('/content-experiments',json={**body,'title':'Другое сравнение'}).status_code==409
    assert client.post('/content-experiments',json={**body,'idempotency_key':'experiment-test-2'}).status_code==409
    assert client.patch('/content-experiments/'+row['id'],json={'version':1,'action':'cancel','reason':'Не готов трафик'}).status_code==200
    assert client.post('/content-experiments',json={**body,'idempotency_key':'experiment-test-2'}).status_code==201
    with Session(app.state.engine) as db:assert len(db.scalars(select(ContentExperiment)).all())==2


def test_measurement_precision_completion_and_cas(client):
    body=setup(client);row=create_running(client,body);path='/content-experiments/'+row['id']
    assert client.patch(path,json={'version':2,'action':'complete','winner':'B','reason':'Выше наблюдаемый CTR'}).status_code==422
    saved=client.put(path+'/observations',json=observation());assert saved.status_code==200,saved.text
    report=saved.json()
    assert report['rates']['A']['ctr_pct']=='10.00' and report['rates']['B']['ctr_pct']=='12.00'
    assert report['rates']['B']['order_conversion_pct']=='10.00'
    assert report['statistical_significance'] is None and not report['causal_effect_verified']
    assert client.put(path+'/observations',json=observation()).status_code==409
    finished=client.patch(path,json={'version':3,'action':'complete','winner':'B','reason':'Описательный CTR выше, причинность не подтверждена'})
    assert finished.status_code==200 and finished.json()['winner']=='B'
    assert finished.json()['external_writes']==0 and not finished.json()['traffic_managed']
    assert client.put(path+'/observations',json=observation(4)).status_code==422
    assert any(a['action']=='content.experiment_observed' for a in client.get('/audit').json())


@pytest.mark.parametrize('extra',[
    {'A':{'impressions':1,'clicks':2,'orders':0}}, {'B':{'impressions':5,'clicks':1,'orders':2}},
    {'A':{'impressions':True,'clicks':0,'orders':0}}, {'source_note':'   '},
    {'comparability_note':' '}, {'period_end':'2025-01-06'},
])
def test_invalid_measurement_atomic(client,extra):
    row=create_running(client,setup(client));path='/content-experiments/'+row['id']+'/observations'
    assert client.put(path,json=observation(**extra)).status_code==422
    with Session(app.state.engine) as db:
        row=db.get(ContentExperiment,row['id']);assert row.version==2 and row.observations=={}


def test_zero_data_can_only_close_inconclusive(client):
    row=create_running(client,setup(client));path='/content-experiments/'+row['id']
    body=observation(A={'impressions':0,'clicks':0,'orders':0},B={'impressions':0,'clicks':0,'orders':0})
    report=client.put(path+'/observations',json=body).json()
    assert report['rates']['A']['ctr_pct'] is None and not report['minimum_exposure_met']
    assert client.patch(path,json={'version':3,'action':'complete','winner':'A','reason':'Выбор без показов'}).status_code==422
    assert client.patch(path,json={'version':3,'action':'complete','winner':'inconclusive','reason':'Наблюдений недостаточно'}).status_code==200


def test_stale_variants_block_start_measurement_and_decision(client):
    body=setup(client);row=create_running(client,body);path='/content-experiments/'+row['id']
    with Session(app.state.engine) as db:
        card=db.get(ContentCard,body['card_a_id']);card.version+=1;card.title='Изменённое название';db.commit()
    assert not client.get('/content-experiments').json()[0]['variants_current']
    assert client.put(path+'/observations',json=observation()).status_code==409
    assert client.patch(path,json={'version':2,'action':'complete','winner':'inconclusive','reason':'Вариант изменён'}).status_code==409
    assert client.patch(path,json={'version':2,'action':'cancel','reason':'Вариант изменён'}).status_code==200
    with Session(app.state.engine) as db:assert db.get(ContentExperiment,row['id']).observations=={}


def test_roles_and_tenant_isolation(client):
    body=setup(client);row=create_running(client,body);path='/content-experiments/'+row['id']
    login(client,'marketplace_manager')
    assert client.get('/content-experiments').status_code==200
    options=client.get('/content-experiments/options')
    assert options.status_code==200 and len(options.json())==2
    assert set(options.json()[0])=={'id','sku_id','channel','title','status','version'}
    assert client.put(path+'/observations',json=observation()).status_code==200
    assert client.post('/content-experiments',json=body).status_code==403
    login(client,'designer')
    assert client.put(path+'/observations',json=observation(3)).status_code==403
    assert client.patch(path,json={'version':3,'action':'complete','winner':'A','reason':'Дизайнер выбрал'}).status_code==403
    login(client,'viewer')
    assert client.get('/content-experiments').status_code==200
    assert client.patch(path,json={'version':3,'action':'cancel','reason':'Отмена зрителем'}).status_code==403
    app.dependency_overrides[actor]=lambda:{'id':'foreign','tenant_id':'foreign','roles':['head']}
    assert client.get('/content-experiments').json()==[]
    assert client.get('/content-experiments/options').json()==[]
    assert client.patch(path,json={'version':3,'action':'cancel','reason':'Чужая организация'}).status_code==404
    assert client.post('/content-experiments',json=body).status_code==404


def test_unapproved_different_channel_and_same_card_rejected(client):
    body=setup(client)
    assert client.post('/content-experiments',json={**body,'card_b_id':body['card_a_id']}).status_code==422
    with Session(app.state.engine) as db:
        card=db.get(ContentCard,body['card_b_id']);card.status='draft';db.commit()
    assert client.post('/content-experiments',json=body).status_code==422
    with Session(app.state.engine) as db:
        card=db.get(ContentCard,body['card_b_id']);card.status='approved';card.channel='Ozon';db.commit()
    assert client.post('/content-experiments',json=body).status_code==422


def test_future_measurement_rejected(client):
    future=(date.today()+timedelta(days=2)).isoformat()
    body=setup(client,period_start=future,period_end=future)
    row=create_running(client,body)
    assert client.put('/content-experiments/'+row['id']+'/observations',json=observation(period_start=future,period_end=future)).status_code==422
