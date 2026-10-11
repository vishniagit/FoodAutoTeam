from datetime import timedelta
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.models import Base,SKU,Task,Audit,now
from apps.api.calendar_models import BusinessCalendar
from apps.api.workspace_models import Supplier,Quote
from apps.api.food_models import FoodSpecification
from apps.api.rfq_models import RFQRequest,RFQEvent
from apps.api.domains import rfq
from apps.api.services.rfq import rfq_scan
from apps.api.security import actor


@pytest.fixture
def requests():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for identity,tenant in [('sku','one'),('other-sku','one'),('foreign-sku','two')]:db.add(SKU(id=identity,tenant_id=tenant,code=identity,name='Товар',category='Еда',stock=10,price=100,cost=50))
        for identity,tenant in [('supplier','one'),('other-supplier','one'),('foreign-supplier','two')]:db.add(Supplier(id=identity,tenant_id=tenant,name=identity,country='RU',language='Русский',lead_days=5,moq=1,pack_size=1))
        db.add(FoodSpecification(id='food',tenant_id='one',sku_id='sku',ingredients='Яблоки',allergens=[],net_weight_g=100,source_note='ТЗ от технолога',facts_confirmed=False))
        for identity,tenant,supplier,sku in [('quote','one','supplier','sku'),('wrong','one','other-supplier','sku'),('foreign','two','foreign-supplier','foreign-sku')]:
            db.add(Quote(id=identity,tenant_id=tenant,supplier_id=supplier,sku_id=sku,quantity=2,unit_price=100,shipping=10,duties=0,tax=0,certification=0,currency='CNY',exchange_rate=2,rate_date=now().date(),source='Ручное КП поставщика'))
        db.commit()
    app=FastAPI();app.state.engine=engine;app.include_router(rfq.router)
    user={'id':'buyer','tenant_id':'one','roles':['buyer'],'demo':False}
    app.dependency_overrides[actor]=lambda:user
    with TestClient(app) as client:yield client,engine,user
    engine.dispose()


def draft(**changes):
    return {'supplier_id':'supplier','supplier_version':1,'sku_id':'sku','sku_version':1,'quantity':2,
        'deadline_at':(now()+timedelta(days=3)).isoformat(),'conditions':'Упаковка 100 г, без повреждений','conditions_source':'ТЗ технолога 2026-10','idempotency_key':'create-key',**changes}


def create(client,**changes):
    response=client.post('/rfqs',json=draft(**changes));assert response.status_code==201,response.text
    return response.json()['request']


def evidence(row,kind='outgoing',**changes):
    return {'version':row['version'],'kind':kind,'occurred_at':now().isoformat(),'source':'Письмо в почтовом клиенте 123','note':'Отправлено вручную пользователем','idempotency_key':kind+'-key',**changes}


def outgoing(client,row,**changes):
    response=client.post(f"/rfqs/{row['id']}/events",json=evidence(row,**changes));assert response.status_code==200,response.text
    return response.json()['request']


def test_frozen_russian_draft_idempotency_and_no_supplier_mutation(requests):
    client,engine,_=requests;body=draft();a=client.post('/rfqs',json=body);row=a.json()['request']
    assert row['status']=='draft' and row['cycle']==0 and 'не подтверждены' in row['text']
    assert 'Количество: 2' in row['text'] and 'автоматического перевода' in row['text']
    assert client.post('/rfqs',json=body).json()['unchanged'] is True
    assert client.post('/rfqs',json={**body,'quantity':3}).status_code==409
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(RFQRequest))==1
        assert db.get(Supplier,'supplier').status=='found' and db.get(Supplier,'supplier').version==1
        db.get(SKU,'sku').name='Новое имя';db.get(FoodSpecification,'food').ingredients='Другой состав';db.commit()
    detail=client.get(f"/rfqs/{row['id']}")
    assert detail.headers['cache-control']=='no-store' and detail.json()['request']['text']==row['text']


@pytest.mark.parametrize('model,field,value',[(SKU,'name','Изменённый товар'),(FoodSpecification,'ingredients','Другой состав'),(Supplier,'status','blocked')])
def test_outgoing_rejects_changed_snapshot_even_without_version_increment(requests,model,field,value):
    client,engine,_=requests;row=create(client)
    with Session(engine) as db:
        setattr(db.get(model,'food' if model==FoodSpecification else 'sku' if model==SKU else 'supplier'),field,value);db.commit()
    assert client.post(f"/rfqs/{row['id']}/events",json=evidence(row)).status_code==409
    assert client.get(f"/rfqs/{row['id']}").json()['request']['status']=='draft'


def test_draft_edit_cas_refreshes_sources_and_preserves_immutable_history(requests):
    client,engine,_=requests;row=create(client)
    with Session(engine) as db:
        sku=db.get(SKU,'sku');sku.name='Обновлённый';sku.version=2;db.commit()
    body=draft(version=1,sku_version=2,conditions='Новые технические условия',idempotency_key='edit-key')
    response=client.put(f"/rfqs/{row['id']}",json=body);assert response.status_code==200
    updated=response.json()['request'];assert updated['version']==2 and 'Обновлённый' in updated['text']
    assert client.put(f"/rfqs/{row['id']}",json=body).json()['unchanged'] is True
    assert client.put(f"/rfqs/{row['id']}",json={**body,'idempotency_key':'stale-key'}).status_code==409
    sent=outgoing(client,updated)
    assert client.put(f"/rfqs/{row['id']}",json={**body,'version':sent['version'],'idempotency_key':'after-send'}).status_code==422
    assert client.get(f"/rfqs/{row['id']}").json()['events'][0]['data']['text']==row['text']


def test_manual_evidence_idempotency_and_quote_snapshot_tco(requests):
    client,engine,_=requests;row=create(client);body=evidence(row)
    sent=client.post(f"/rfqs/{row['id']}/events",json=body).json()['request']
    assert sent['status']=='waiting' and sent['cycle']==1
    assert client.post(f"/rfqs/{row['id']}/events",json={**body,'idempotency_key':'stale-outgoing'}).status_code==409
    assert client.post(f"/rfqs/{row['id']}/events",json=body).json()['unchanged'] is True
    assert client.post(f"/rfqs/{row['id']}/events",json={**body,'note':'Другой текст'}).status_code==409
    incoming=evidence(sent,'incoming',quote_id='quote',idempotency_key='reply')
    response=client.post(f"/rfqs/{row['id']}/events",json=incoming)
    assert response.status_code==200
    data=response.json()['event']['data']['quote'];assert data['tco_rub']=='410.00' and data['unit_tco']=='205.00'
    assert response.json()['request']['status']=='responded'
    with Session(engine) as db:
        db.get(Quote,'quote').unit_price=999;db.commit()
    assert client.get(f"/rfqs/{row['id']}").json()['events'][-1]['data']['quote']['unit_price']=='100.00'


@pytest.mark.parametrize('quote,status',[('wrong',422),('foreign',404)])
def test_quote_association_must_match_tenant_supplier_and_sku(requests,quote,status):
    client,_,_=requests;row=outgoing(client,create(client))
    assert client.post(f"/rfqs/{row['id']}/events",json=evidence(row,'incoming',quote_id=quote)).status_code==status


def test_reminder_dedup_closed_task_no_regrowth_and_new_cycle(requests):
    client,engine,_=requests;row=outgoing(client,create(client));future=now()+timedelta(days=4)
    with Session(engine) as db:
        rfq_scan(db,future);db.commit();rfq_scan(db,future);db.commit()
        tasks=db.scalars(select(Task)).all();assert len(tasks)==1
        tasks[0].status='done';db.commit();rfq_scan(db,future);db.commit()
        assert db.scalar(select(func.count()).select_from(Task))==1
    reply=client.post(f"/rfqs/{row['id']}/events",json=evidence(row,'incoming')).json()['request']
    next_cycle=outgoing(client,reply,idempotency_key='followup',deadline_at=(now()+timedelta(days=5)).isoformat())
    assert next_cycle['cycle']==2
    with Session(engine) as db:
        rfq_scan(db,now()+timedelta(days=6));db.commit()
        assert db.scalar(select(func.count()).select_from(Task))==2
    closed=client.post(f"/rfqs/{row['id']}/events",json=evidence(next_cycle,'close')).json()['request']
    assert closed['status']=='closed'
    with Session(engine) as db:
        assert all(task.status=='done' for task in db.scalars(select(Task)))
        rfq_scan(db,now()+timedelta(days=7));db.commit()
        assert db.scalar(select(func.count()).select_from(Task))==2
    assert client.post(f"/rfqs/{row['id']}/events",json=evidence(closed,idempotency_key='reopen')).status_code==422


def test_tenant_and_role_permissions_and_wrong_source(requests):
    client,_,user=requests;row=create(client)
    assert client.post('/rfqs',json=draft(sku_id='foreign-sku',idempotency_key='foreign')).status_code==404
    user['tenant_id']='two';assert client.get('/rfqs').json()==[]
    assert client.get(f"/rfqs/{row['id']}").status_code==404
    user['tenant_id']='one';user['roles']=['finance'];assert client.get('/rfqs').status_code==200
    assert client.post('/rfqs',json=draft()).status_code==403
    user['roles']=['viewer'];assert client.get('/rfqs').status_code==403


def test_aware_bounded_dates_and_invalid_transition(requests):
    client,_,_=requests
    assert client.post('/rfqs',json=draft(deadline_at='2026-12-01T12:00:00')).status_code==422
    assert client.post('/rfqs',json=draft(deadline_at=(now()+timedelta(days=366)).isoformat())).status_code==422
    assert client.post('/rfqs',json=draft(quantity=True)).status_code==422
    assert client.post('/rfqs',json=draft(sku_version=1.0)).status_code==422
    row=create(client)
    assert client.post(f"/rfqs/{row['id']}/events",json=evidence(row,'incoming')).status_code==422
    assert client.post(f"/rfqs/{row['id']}/events",json=evidence(row,occurred_at=(now()+timedelta(hours=1)).isoformat())).status_code==422
    sent=outgoing(client,row)
    assert client.post(f"/rfqs/{row['id']}/events",json=evidence(sent,'incoming',occurred_at=(now()-timedelta(days=1)).isoformat())).status_code==422


def test_evidence_and_resolved_reminder_rollback_if_audit_fails(requests,monkeypatch):
    client,engine,_=requests;row=outgoing(client,create(client))
    with Session(engine) as db:rfq_scan(db,now()+timedelta(days=4));db.commit()
    original=rfq.log
    def failed(db,*args,**kwargs):original(db,*args,**kwargs);db.flush();raise RuntimeError('Audit down')
    monkeypatch.setattr(rfq,'log',failed)
    with pytest.raises(RuntimeError):client.post(f"/rfqs/{row['id']}/events",json=evidence(row,'incoming'))
    with Session(engine) as db:
        assert db.get(RFQRequest,row['id']).status=='waiting' and db.get(RFQRequest,row['id']).version==2
        assert db.scalar(select(Task)).status=='open'
        assert db.scalar(select(func.count()).select_from(RFQEvent))==2
        assert db.scalar(select(func.count()).select_from(Audit))==2


def test_scanner_caller_rollback_and_no_food_snapshot(requests):
    client,engine,_=requests;row=outgoing(client,create(client,sku_id='other-sku'))
    assert row['source_snapshot']['food'] is None and 'не заполнена' in row['text']
    with Session(engine) as db:rfq_scan(db,now()+timedelta(days=4));db.flush();db.rollback()
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Task))==0


@pytest.mark.parametrize('action',['incoming','close','cancel'])
def test_response_and_terminal_actions_resolve_active_reminder_without_regrowth(requests,action):
    client,engine,_=requests;row=outgoing(client,create(client))
    with Session(engine) as db:rfq_scan(db,now()+timedelta(days=4));db.commit()
    response=client.post(f"/rfqs/{row['id']}/events",json=evidence(row,action))
    assert response.status_code==200
    with Session(engine) as db:
        assert db.scalar(select(Task)).status=='done'
        rfq_scan(db,now()+timedelta(days=5));db.commit()
        assert db.scalar(select(func.count()).select_from(Task))==1
