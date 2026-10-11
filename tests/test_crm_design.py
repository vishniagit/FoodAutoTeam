import base64
import struct
import zlib
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from apps.api.main import app
from apps.api.security import actor, ROLES
from test_api import client, login
from test_workspace import sku


def customer(client):
    r=client.post('/crm/customers',json={'name':'Тестовый клиент','company':'Магазин','email':'team@example.org'})
    assert r.status_code==201,r.text
    return r.json()


def deal(client,c,amount='1000.50',**values):
    r=client.post('/crm/deals',json={'customer_id':c['id'],'title':'Оптовая поставка','amount':amount,'expected_on':'2030-01-01',**values})
    assert r.status_code==201,r.text
    return r.json()


def png(width=64,height=64):
    def chunk(kind,data):return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    raw=(b'\x00'+b'\x30\x80\x50\xff'*width)*height
    data=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')
    return 'data:image/png;base64,'+base64.b64encode(data).decode()


def creative(client):
    product=sku(client)
    p=client.post('/design/presets',json={'name':'Тестовый бренд'}).json()
    a=client.post('/design/assets',json={'sku_id':product['id'],'name':'Фото товара','rights':'Тестовая лицензия','png':png()}).json()
    return {'sku_id':product['id'],'preset_id':p['id'],'preset_version':1,'source_asset_id':a['id'],'title':'Карточка товара','brief':'Проверка композиции','composition':{'headline':'Гранола с миндалём','layout':'portrait'},'png':png(1200,1500)}


def test_crm_pipeline_money_followups_and_close(client):
    login(client)
    c=customer(client);d=deal(client,c,amount='0.10');deal(client,c,amount='0.20')
    assert client.get('/crm/deals').json()['open_amount']=='0.30'
    a=client.post('/crm/deals/'+d['id']+'/activities',json={'kind':'call','text':'Уточнить объём заказа','due_days':2})
    assert a.status_code==201,a.text
    identity=a.json()['task_id']
    assert any(t['id']==identity and t['source']=='crm_followup' for t in client.get('/tasks').json())
    assert client.patch('/crm/deals/'+d['id'],json={'version':1,'stage':'won'}).status_code==422
    for version,stage in enumerate(['qualified','proposal','negotiation','won'],1):
        assert client.patch('/crm/deals/'+d['id'],json={'version':version,'stage':stage}).status_code==200
    summary=client.get('/crm/deals').json()
    assert summary['won_amount']=='0.10' and summary['open_amount']=='0.20'
    assert client.get('/crm/deals/'+d['id']+'/activities').json()[0]['task_status']=='cancelled'
    assert client.post('/crm/deals/'+d['id']+'/activities',json={'kind':'meeting','text':'Закрытая сделка'}).status_code==422
    assert client.post('/crm/deals/'+d['id']+'/activities',json={'kind':'note','text':'Итог переговоров'}).status_code==201


def test_crm_lost_reason_customer_archive_and_versions(client):
    login(client);c=customer(client);d=deal(client,c)
    assert client.patch('/crm/deals/'+d['id'],json={'version':1,'stage':'lost'}).status_code==422
    assert client.patch('/crm/deals/'+d['id'],json={'version':1,'stage':'qualified'}).status_code==200
    assert client.patch('/crm/deals/'+d['id'],json={'version':1,'stage':'proposal'}).status_code==409
    assert client.patch('/crm/deals/'+d['id'],json={'version':2,'stage':'lost','reason':'Отложена закупка'}).status_code==200
    assert client.patch('/crm/deals/'+d['id'],json={'version':3,'stage':'new','reason':'Возобновлён запрос'}).status_code==200
    assert client.put('/crm/customers/'+c['id'],json={'name':c['name'],'active':False,'version':1}).status_code==200
    assert client.post('/crm/deals',json={'customer_id':c['id'],'title':'Другой заказ','amount':'10','expected_on':'2030-01-01'}).status_code==422
    assert client.put('/crm/customers/'+c['id'],json={'name':c['name'],'active':True,'version':1}).status_code==409


def test_crm_owner_transfer_and_person_access(client):
    login(client);c=customer(client);d=deal(client,c)
    a=client.post('/crm/deals/'+d['id']+'/activities',json={'kind':'meeting','text':'Обсудить ассортимент'}).json()
    login(client,'product_manager')
    assert client.patch('/crm/deals/'+d['id'],json={'version':1,'stage':'qualified'}).status_code==403
    login(client)
    body={'customer_id':c['id'],'title':'Новый объём','amount':'2000.75','expected_on':'2030-02-01','owner_role':'product_manager','version':1}
    assert client.put('/crm/deals/'+d['id'],json=body).status_code==200
    assert client.put('/crm/deals/'+d['id'],json=body).status_code==409
    login(client,'product_manager')
    assert client.patch('/crm/deals/'+d['id'],json={'version':2,'stage':'qualified'}).status_code==200
    task=next(t for t in client.get('/tasks').json() if t['id']==a['task_id'])
    assert task['role']=='product_manager' and task['version']==2


@pytest.mark.parametrize('role',list(ROLES))
def test_crm_design_role_boundaries(client,role):
    login(client,role)
    assert client.get('/crm/customers').status_code==(200 if role in ('head','admin','product_manager','marketplace_manager') else 403)
    assert client.get('/design/assets').status_code==(200 if role in ('head','admin','product_manager','designer') else 403)
    assert client.post('/crm/customers',json={'name':'Клиент'}).status_code==(201 if role in ('head','admin','product_manager','marketplace_manager') else 403)
    assert client.post('/design/presets',json={'name':'Бренд'}).status_code==(201 if role in ('head','admin','product_manager','designer') else 403)


def test_design_real_png_dimensions_invalid_inputs_and_no_partial_assets(client):
    login(client);body=creative(client)
    assert client.post('/design/projects',json={**body,'png':png(1200,1200)}).status_code==422
    assert len(client.get('/design/assets').json())==1
    assert client.post('/design/presets',json={'name':'Бренд','accent':'url(evil)'}).status_code==422
    invalid=client.post('/design/assets',json={'sku_id':body['sku_id'],'name':'Ошибка','rights':'Лицензия','png':'data:image/png;base64,'+base64.b64encode(b'<svg/>').decode()})
    assert invalid.status_code==422
    assert client.post('/design/projects',json={**body,'composition':{'headline':'Лечит любые болезни'}}).status_code==422
    assert len(client.get('/design/assets').json())==1
    saved=client.post('/design/projects',json=body)
    assert saved.status_code==201,saved.text
    p=client.get('/design/projects').json()[0]
    image=client.get('/design/assets/'+p['result_asset_id']+'/image')
    assert image.status_code==200 and image.headers['content-type']=='image/png'
    assert image.content[:8]==b'\x89PNG\r\n\x1a\n' and image.headers['cache-control']=='no-store'


def test_design_versions_approval_and_immutable_previous_image(client):
    login(client);body=creative(client)
    p=client.post('/design/projects',json=body).json()
    original=client.get('/design/projects').json()[0]['result_asset_id']
    login(client,'designer')
    assert client.patch('/design/projects/'+p['id'],json={'version':1,'action':'submit'}).status_code==200
    assert client.patch('/design/projects/'+p['id'],json={'version':2,'action':'approve'}).status_code==403
    login(client,'product_manager')
    assert client.patch('/design/projects/'+p['id'],json={'version':2,'action':'reject'}).status_code==422
    assert client.patch('/design/projects/'+p['id'],json={'version':2,'action':'approve'}).json()['status']=='approved'
    updated=client.put('/design/projects/'+p['id'],json={**body,'version':3,'title':'Обновлённая карточка'})
    assert updated.status_code==200 and updated.json()['status']=='draft'
    assert client.put('/design/projects/'+p['id'],json={**body,'version':3}).status_code==409
    assert client.get('/design/assets/'+original+'/image').status_code==200
    assert len(client.get('/design/assets').json())==3
    assert client.get('/design/projects').json()[0]['result_asset_id']!=original


def test_crm_design_tenant_related_ids_and_image_are_isolated(client):
    login(client);c=customer(client);d=deal(client,c);body=creative(client)
    project=client.post('/design/projects',json=body).json()
    app.dependency_overrides[actor]=lambda:{'id':'other','tenant_id':'other','roles':['head'],'demo':False}
    assert client.get('/crm/customers').json()==[]
    assert client.get('/design/assets').json()==[]
    assert client.get('/design/assets/'+body['source_asset_id']+'/image').status_code==404
    assert client.get('/crm/deals/'+d['id']+'/activities').status_code==404
    assert client.post('/crm/deals',json={'customer_id':c['id'],'title':'Чужая сделка','amount':'100','expected_on':'2030-01-01'}).status_code==404
    assert client.post('/design/projects',json=body).status_code==404
    assert client.patch('/design/projects/'+project['id'],json={'version':1,'action':'submit'}).status_code==404


def test_design_rejects_corrupt_and_expanding_png(client):
    login(client);body=creative(client)
    valid=base64.b64decode(png().split(',',1)[1])
    corrupt=bytearray(valid);corrupt[45]^=1
    # Replace declared dimensions while preserving CRC: decoded pixels exceed IHDR.
    expanding=bytearray(base64.b64decode(png(256,256).split(',',1)[1]))
    expanding[16:24]=struct.pack('>II',32,32)
    expanding[29:33]=struct.pack('>I',zlib.crc32(expanding[12:29])&0xffffffff)
    for payload in (corrupt,expanding,valid+b'extra'):
        value='data:image/png;base64,'+base64.b64encode(payload).decode()
        assert client.post('/design/assets',json={'sku_id':body['sku_id'],'name':'Ошибка','rights':'Тестовый файл','png':value}).status_code==422
    assert len(client.get('/design/assets').json())==1
    login(client,'marketplace_manager')
    assert client.get('/design/assets/'+body['source_asset_id']+'/image').status_code==403


def test_crm_design_migration_preserves_existing_data_and_blocks_loss(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'creative-migration.db'))
    config=Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection']=connection
        command.upgrade(config,'b00042313aeb')
        connection.execute(text("INSERT INTO tasks (id,tenant_id,title,role,status,priority,source,due_at,version,created_at,updated_at) VALUES ('old','demo','Existing task','buyer','open','normal','manual','2030-01-01',1,'2026-01-01','2026-01-01')"))
        command.upgrade(config,'head')
        command.downgrade(config,'b00042313aeb')
        command.upgrade(config,'head')
        connection.execute(text("INSERT INTO crm_customers (id,tenant_id,name,company,email,phone,source,note,active,version,created_at,updated_at) VALUES ('customer','demo','Synthetic customer','','','','demo','',1,1,'2026-01-01','2026-01-01')"))
        with pytest.raises(RuntimeError,match='Cannot downgrade used CRM/design'):
            command.downgrade(config,'b00042313aeb')
        assert connection.execute(text('SELECT COUNT(*) FROM crm_customers')).scalar()==1
        assert connection.execute(text("SELECT title FROM tasks WHERE id='old'")).scalar()=='Existing task'
    engine.dispose()
