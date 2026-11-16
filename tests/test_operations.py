from uuid import uuid4
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Approval, ApprovalTemplate, Base, Notification, Rule, SKU, Task, now
from apps.api.security import actor
from apps.api.database import migrate
from apps.api.services.automation import scheduler_tick
from test_api import client, login

def product(**changes):
    return {'code':'ST-NEW','name':'Новый продукт','category':'Снеки','brand':'Slim Team','price':'149.90','cost':'55.05','stock':40,'channels':['WB','Ozon'],'ean':'4601234567893',**changes}

def create_sku(client,**changes):
    response=client.post('/catalog',json=product(**changes))
    assert response.status_code==201,response.text
    return response.json()

def route(client):
    return next(t for t in client.get('/approval-templates').json() if t['name']=='Выпуск товара')

def request_approval(client,sku):
    response=client.post('/approvals',json={'title':'Выпустить новый товар','template_id':route(client)['id'],'object_type':'sku','object_id':sku['id'],'object_version':sku['version']})
    assert response.status_code==201,response.text
    return response.json()

def test_catalog_ean_uniqueness_and_decimal(client):
    login(client)
    s=create_sku(client)
    assert s['status']=='draft' and s['price']=='149.90' and s['cost']=='55.05'
    assert client.post('/catalog',json=product(code='other')).status_code==409
    assert client.post('/catalog',json=product(ean=None)).status_code==409
    assert client.post('/catalog',json=product(code='new',ean='4601234567890')).status_code==422
    assert client.post('/catalog',json=product(code='new',ean=None,price='0')).status_code==422
    assert client.post('/catalog',json=product(code='new',ean=None,price='1.001')).status_code==422
    assert client.post('/catalog',json=product(code='new',ean=None,channels=['WB','WB'])).status_code==422
    login(client,'designer')
    assert all('cost' not in p for p in client.get('/catalog').json())
    assert client.post('/catalog',json=product(code='forbidden',ean=None)).status_code==403

def test_sequential_approval_no_bypass_and_history(client):
    login(client)
    s=create_sku(client)
    a=request_approval(client,s)
    assert a['current_role']=='finance' and not a['can_decide']
    assert client.post('/approvals/'+a['id']+'/decision',json={'version':1,'decision':'approve'}).status_code==403
    assert client.post('/approvals',json={'title':'Повторная заявка','template_id':route(client)['id'],'object_type':'sku','object_id':s['id'],'object_version':s['version']}).status_code==409
    login(client,'finance')
    a=client.post('/approvals/'+a['id']+'/decision',json={'version':1,'decision':'approve','comment':'Себестоимость проверена'}).json()
    assert a['current_role']=='head' and a['version']==2 and a['status']=='pending'
    assert client.post('/approvals/'+a['id']+'/decision',json={'version':1,'decision':'approve'}).status_code==409
    login(client)
    a=client.post('/approvals/'+a['id']+'/decision',json={'version':2,'decision':'approve','comment':'Готов к запуску'}).json()
    assert a['status']=='approved' and len(a['decisions'])==2
    assert next(p for p in client.get('/catalog').json() if p['id']==s['id'])['status']=='active'
    assert client.post('/approvals/'+a['id']+'/decision',json={'version':a['version'],'decision':'approve'}).status_code==409

def test_product_changes_supersede_pending_and_approved(client):
    login(client)
    s=create_sku(client)
    a=request_approval(client,s)
    updated=client.put('/catalog/'+s['id'],json=product(version=1,price='159.90')).json()
    assert updated['version']==2
    assert client.get('/approvals').json()[0]['status']=='superseded'
    assert all(n['resolved_at'] for n in client.get('/notifications').json() if n['kind']=='approval.waiting')
    assert client.put('/catalog/'+s['id'],json=product(version=1)).status_code==409
    a=request_approval(client,updated)
    login(client,'finance')
    client.post('/approvals/'+a['id']+'/decision',json={'version':1,'decision':'approve'})
    login(client)
    client.post('/approvals/'+a['id']+'/decision',json={'version':2,'decision':'approve'})
    result=client.put('/catalog/'+s['id'],json=product(version=2,price='169.90')).json()
    assert result['status']=='draft'
    assert all(a['status']=='superseded' for a in client.get('/approvals').json())

def test_rejection_comment_and_route_snapshot(client):
    login(client)
    s=create_sku(client)
    template=route(client)
    a=request_approval(client,s)
    assert client.put('/approval-templates/'+template['id'],json={'name':template['name'],'roles':['head'],'version':1}).status_code==200
    assert client.get('/approvals').json()[0]['route']==['finance','head']
    login(client,'finance')
    assert client.post('/approvals/'+a['id']+'/decision',json={'version':1,'decision':'reject'}).status_code==422
    rejected=client.post('/approvals/'+a['id']+'/decision',json={'version':1,'decision':'reject','comment':'Уточнить себестоимость'}).json()
    assert rejected['status']=='rejected'
    login(client,'designer')
    assert client.get('/approvals').json()==[]
    assert client.post('/approval-templates',json={'name':'Новый маршрут','roles':['head']}).status_code==403
    login(client)
    assert client.post('/approval-templates',json={'name':'Новый маршрут','roles':['head','head']}).status_code==422
    assert client.post('/approval-templates',json={'name':'Новый маршрут','roles':['viewer']}).status_code==422

def test_commercial_edit_preserves_stock_and_snapshot_finance_access(client):
    login(client)
    s=create_sku(client)
    t=client.post('/approval-templates',json={'name':'Упаковка и экономика','roles':['designer','finance','head']}).json()
    a=client.post('/approvals',json={'title':'Проверить упаковку','template_id':t['id'],'object_type':'sku','object_id':s['id'],'object_version':1}).json()
    assert a['snapshot']['cost']=='55.05'
    client.patch('/catalog/'+s['id']+'/stock',json={'stock':300})
    assert client.get('/approvals').json()[0]['status']=='pending'
    login(client,'designer')
    assert 'cost' not in client.get('/approvals').json()[0]['snapshot']
    login(client)
    updated=client.put('/catalog/'+s['id'],json=product(version=1,price='159.90',stock=40)).json()
    assert updated['stock']==300

def test_archive_restore_preserves_history_and_disables_reorder(client):
    login(client)
    s=create_sku(client)
    a=request_approval(client,s)
    archived=client.post('/catalog/'+s['id']+'/archive',json={'version':1}).json()
    assert archived['status']=='archived' and archived['version']==2
    assert client.get('/approvals').json()[0]['status']=='superseded'
    assert client.post('/approvals',json={'title':'Архив','template_id':route(client)['id'],'object_type':'sku','object_id':s['id'],'object_version':2}).status_code==422
    restored=client.post('/catalog/'+s['id']+'/restore',json={'version':2}).json()
    assert restored['status']=='draft' and restored['version']==3
    assert client.post('/automation/run').json()['created']==3

def test_scheduler_due_retry_idempotence_and_alert_resolution(client):
    login(client)
    r=client.get('/automation').json()[0]
    assert client.put('/automation/'+r['id'],json={'version':1,'enabled':True,'threshold':100,'schedule_minutes':5,'source_note':'Manual scheduler test','idempotency_key':str(uuid4())}).status_code==200
    clock=now()+timedelta(seconds=1)
    result=scheduler_tick(app.state.engine,clock)
    assert result['runs']==1 and result['alerts']==2
    assert scheduler_tick(app.state.engine,clock)['runs']==0
    assert scheduler_tick(app.state.engine,clock)['alerts']==0
    assert len([t for t in client.get('/tasks').json() if t['source']=='stock_low'])==3
    assert client.get('/automation').json()[0]['last_result']['created']==3
    task=next(t for t in client.get('/tasks').json() if t['title']=='Проверить маркировку партии')
    client.patch('/tasks/'+task['id'],json={'status':'in_progress','version':1})
    client.patch('/tasks/'+task['id'],json={'status':'done','version':2})
    scheduler_tick(app.state.engine,clock+timedelta(minutes=1))
    assert all(n['resolved_at'] for n in client.get('/notifications').json() if n['object_ref']==task['id'])
    client.put('/automation/'+r['id'],json={'version':2,'enabled':False,'threshold':100,'schedule_minutes':5,'source_note':'Disable after test','idempotency_key':str(uuid4())})
    assert scheduler_tick(app.state.engine,clock+timedelta(hours=1))['runs']==0

def test_notification_scope_and_tenant_isolation(client):
    login(client)
    s=create_sku(client)
    a=request_approval(client,s)
    login(client,'finance')
    n=client.get('/notifications').json()[0]
    assert client.post('/notifications/'+n['id']+'/read').status_code==200
    login(client,'designer')
    assert client.post('/notifications/'+n['id']+'/read').status_code==404
    app.dependency_overrides[actor]=lambda:{'id':'other','roles':['head'],'tenant_id':'other','demo':False}
    assert client.get('/approvals').json()==[]
    assert client.get('/approval-templates').json()==[]
    assert client.get('/notifications').json()==[]
    assert client.put('/catalog/'+s['id'],json=product(version=1)).status_code==404
    assert client.post('/approvals/'+a['id']+'/decision',json={'version':1,'decision':'approve'}).status_code==404
    other=create_sku(client)
    assert other['id']!=s['id']

def test_migration_adopts_previous_database_without_data_loss(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'old.db'))
    config=Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection']=connection
        command.upgrade(config,'0001')
        connection.execute(text("INSERT INTO skus (id,tenant_id,code,name,category,stock,price,cost,channels,created_at,updated_at) VALUES ('old','old-tenant','OLD','Existing product','Existing',17,10.25,3.10,'[]',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
        connection.execute(text('DROP TABLE alembic_version'))
    migrate(engine)
    with engine.connect() as connection:
        row=connection.execute(text("SELECT code,stock,version,status FROM skus WHERE id='old'")).one()
        assert tuple(row)==('OLD',17,1,'active')
        assert compare_metadata(MigrationContext.configure(connection),Base.metadata)==[]
    migrate(engine)
    with engine.begin() as connection:
        config.attributes['connection']=connection
        command.downgrade(config,'0001')
        assert 'version' not in {c['name'] for c in inspect(connection).get_columns('skus')}
        command.upgrade(config,'head')
        assert connection.scalar(text("SELECT stock FROM skus WHERE id='old'"))==17

def test_two_simultaneous_decisions_are_not_duplicated(client):
    login(client)
    t=client.post('/approval-templates',json={'name':'Одно решение','roles':['head']}).json()
    a=client.post('/approvals',json={'title':'Тест конкурентного решения','template_id':t['id']}).json()
    def decide(_):
        return client.post('/approvals/'+a['id']+'/decision',json={'version':1,'decision':'approve','comment':'Reviewed own synthetic decision'}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes=list(pool.map(decide,range(2)))
    assert sorted(codes)==[200,409]
    assert len(client.get('/approvals').json()[0]['decisions'])==1

def test_failed_scheduler_run_rolls_back_claim_and_domain_changes(client,monkeypatch):
    login(client)
    r=client.get('/automation').json()[0]
    client.put('/automation/'+r['id'],json={'version':1,'enabled':True,'threshold':100,'schedule_minutes':5,'source_note':'Manual scheduler test','idempotency_key':str(uuid4())})
    from apps.api.services import automation
    original=automation.run_rule
    def failing(db,rule,user,instant):
        original(db,rule,user,instant)
        raise RuntimeError('Controlled failure')
    monkeypatch.setattr(automation,'run_rule',failing)
    clock=now()+timedelta(seconds=1)
    with pytest.raises(RuntimeError,match='Controlled failure'):
        scheduler_tick(app.state.engine,clock)
    assert not any(t['source']=='stock_low' for t in client.get('/tasks').json())
    assert client.get('/automation').json()[0]['last_run_at'] is None
    monkeypatch.setattr(automation,'run_rule',original)
    assert scheduler_tick(app.state.engine,clock)['runs']==1

def test_unknown_database_is_not_silently_adopted(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'unknown.db'))
    with engine.begin() as connection:connection.execute(text('CREATE TABLE custom_table (id INTEGER PRIMARY KEY)'))
    with pytest.raises(RuntimeError,match='Неизвестная исходная схема'):
        migrate(engine)
    with engine.connect() as connection:assert inspect(connection).get_table_names()==['custom_table']
