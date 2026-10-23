"""Duplicate products: found by name or barcode, merged by moving offers."""
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from apps.api.main import app
from apps.api.models import SKU
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer


def add_pair(db):
    account=db.scalar(select(Account).where(Account.tenant_id=='demo'))
    if not account:
        account=Account(tenant_id='demo',provider='wb',account_key='test-dup',label='Тест',secret_ref='none');db.add(account);db.flush()
    keep=SKU(tenant_id='demo',code='9900000001',name='Тестовая каша с яблоком',category='Каши',stock=0,price=Decimal(0),cost=Decimal(0),channels=['WB'],status='active')
    copy=SKU(tenant_id='demo',code='КАШАТЕСТ',name='Тестовая  каша с яблоком',category='Каши',stock=0,price=Decimal(0),cost=Decimal(0),channels=['WB'],status='archived')
    db.add_all([keep,copy]);db.flush()
    db.add(Offer(tenant_id='demo',account_id=account.id,external_sku='dup-1',article='КАШАТЕСТ',name='Каша',barcodes=[],sku_id=copy.id))
    db.commit();return keep.id,copy.id


def test_duplicates_found_and_merged(client):
    with Session(app.state.engine) as db:
        keep_id,copy_id=add_pair(db)
        from apps.api.services.operations import exception_task
        copy_task=exception_task(db,'demo','v2.s3',copy_id,'Продажи упали: копия','marketplace_manager').id;db.commit()
    login(client);pairs=client.get(f'/v2/products/{keep_id}/duplicates').json()['items']
    assert len(pairs)==1 and pairs[0]['target']['id']==keep_id and pairs[0]['source']['id']==copy_id and pairs[0]['reasons']==['одинаковое название']
    flags={p['id']:p['attention'] for p in client.get('/v2/products?problem=duplicate&limit=1000').json()['items']}
    assert any(f['key']=='duplicate' for f in flags[keep_id])
    pair=pairs[0]
    body={'source_id':copy_id,'target_id':keep_id,'source_version':pair['source']['version'],'target_version':pair['target']['version']}
    login(client,'buyer');assert client.post('/v2/products/merge',json=body).status_code==403
    login(client);r=client.post('/v2/products/merge',json=body);assert r.status_code==200,r.text
    assert r.json()['moved']==1
    with Session(app.state.engine) as db:
        assert db.scalar(select(Offer.sku_id).where(Offer.external_sku=='dup-1'))==keep_id
        assert db.get(SKU,copy_id).status=='archived'
    # The copy is archived: its rule task would never close by itself.
    assert client.get('/v2/tasks/'+copy_task).json()['status']=='cancelled'
    assert client.get(f'/v2/products/{keep_id}/duplicates').json()['items']==[]
    # A second click with the old versions is refused instead of merging twice.
    assert client.post('/v2/products/merge',json=body).status_code==409
    assert client.post('/v2/products/merge',json={**body,'source_id':keep_id,'target_id':copy_id}).status_code in (409,422)


def test_missing_data_and_cost_flags(client):
    with Session(app.state.engine) as db:
        bare=SKU(tenant_id='demo',code='9900000077',name='Товар без данных',category='Без категории',brand='',stock=0,price=Decimal(0),cost=Decimal(0),channels=[],status='active')
        db.add(bare);db.commit();bare_id=bare.id
    login(client);item=next(p for p in client.get('/v2/products?problem=data&limit=1000').json()['items'] if p['id']==bare_id)
    data=next(f for f in item['attention'] if f['key']=='data')
    assert data['detail']=='нет: штрихкод, категория, бренд' and any(f['key']=='cost' for f in item['attention'])
    # Missing data alone does not make a product «need attention».
    assert bare_id not in {p['id'] for p in client.get('/v2/products?problem=any&limit=1000').json()['items']}
    # Cost is a finance matter: a buyer sees the data gap, not the cost.
    login(client,'buyer');item=next(p for p in client.get('/v2/products?problem=data&limit=1000').json()['items'] if p['id']==bare_id)
    assert [f['key'] for f in item['attention']]==['data']


def test_fill_missing_data_with_suggestions(client):
    with Session(app.state.engine) as db:
        account=db.scalar(select(Account).where(Account.tenant_id=='demo'))
        if not account:
            account=Account(tenant_id='demo',provider='wb',account_key='test-fill',label='Тест',secret_ref='none');db.add(account);db.flush()
        model=SKU(tenant_id='demo',code='9900000081',name='Кедровое молоко растворимое 250 грамм',category='Сухие напитки',brand='ТЕСТ БРЕНД',stock=0,price=Decimal(0),cost=Decimal(0),channels=[],status='active')
        bare=SKU(tenant_id='demo',code='9900000082',name='Кедровое молоко растворимое',category='Без категории',brand='',stock=0,price=Decimal(0),cost=Decimal(0),channels=['WB'],status='active')
        db.add_all([model,bare]);db.flush()
        # The marketplace's own code (starts with 2) is not offered as the EAN.
        db.add(Offer(tenant_id='demo',account_id=account.id,external_sku='fill-1',article='9900000082',name=bare.name,barcodes=['2045401210830','4620440670029'],sku_id=bare.id))
        db.commit();bare_id=bare.id
    login(client);r=client.get('/v2/products/fill');assert r.status_code==200,r.text
    item=next(i for i in r.json()['items'] if i['id']==bare_id)
    assert item['missing']==['ean','category','brand']
    assert item['suggest']['ean']['value']=='4620440670029'
    assert item['suggest']['category']=={'value':'Сухие напитки','why':'как у «Кедровое молоко растворимое 250 грамм»'} and item['suggest']['brand']['value']=='ТЕСТ БРЕНД'
    url=f'/v2/products/{bare_id}/fill'
    assert client.patch(url,json={'version':item['version'],'ean':'4620440670028'}).status_code==422
    r=client.patch(url,json={'version':item['version'],'ean':'4620440670029','category':'Сухие напитки','brand':'ТЕСТ БРЕНД'});assert r.status_code==200,r.text
    assert r.json()['changed']==['brand','category','ean']
    assert client.patch(url,json={'version':item['version'],'brand':'Другой'}).status_code==409
    assert bare_id not in {i['id'] for i in client.get('/v2/products/fill').json()['items']}
    with Session(app.state.engine) as db:
        sku=db.get(SKU,bare_id);assert (sku.ean,sku.category,sku.brand)==('4620440670029','Сухие напитки','ТЕСТ БРЕНД')
        other=SKU(tenant_id='demo',code='9900000083',name='Другой товар',category='Без категории',brand='',stock=0,price=Decimal(0),cost=Decimal(0),channels=[],status='active');db.add(other);db.commit();other_id=other.id
    # One barcode, one product; a buyer may look but not change.
    assert client.patch(f'/v2/products/{other_id}/fill',json={'version':1,'ean':'4620440670029'}).status_code==422
    login(client,'buyer');assert client.get('/v2/products/fill').status_code==200
    assert client.patch(f'/v2/products/{other_id}/fill',json={'version':1,'brand':'X'}).status_code==403


def test_product_change_log(client):
    with Session(app.state.engine) as db:
        account=db.scalar(select(Account).where(Account.tenant_id=='demo'))
        if not account:
            account=Account(tenant_id='demo',provider='wb',account_key='test-log',label='Тест',secret_ref='none');db.add(account);db.flush()
        sku=SKU(tenant_id='demo',code='9900000091',name='Товар для журнала',category='Без категории',brand='',stock=0,price=Decimal(0),cost=Decimal(0),channels=[],status='active')
        db.add(sku);db.flush()
        db.add(Offer(tenant_id='demo',account_id=account.id,external_sku='log-1',article='A-1',name=sku.name,barcodes=[],sku_id=sku.id))
        db.commit();sku_id,version=sku.id,sku.version
    login(client)
    assert client.patch(f'/v2/products/{sku_id}/fill',json={'version':version,'category':'Печенье','brand':'ТЕСТ'}).status_code==200
    assert client.patch(f'/v2/products/{sku_id}/cost',json={'version':version+1,'cost':'55.5'}).status_code==200
    r=client.get(f'/v2/products/{sku_id}/changes');assert r.status_code==200,r.text
    items=r.json()['items']
    assert items[0]['text']=='Изменена себестоимость' and items[0]['lines']==['0,00 ₽ → 55,50 ₽']
    edit=items[1];assert edit['text']=='Изменены данные' and 'Категория: Без категории → Печенье' in edit['lines'] and 'Бренд: — → ТЕСТ' in edit['lines']
    assert edit['who']=='Руководитель (демо)'
    # Cost is a finance matter: a buyer sees the data edit, not the cost.
    login(client,'buyer');texts=[i['text'] for i in client.get(f'/v2/products/{sku_id}/changes').json()['items']]
    assert texts==['Изменены данные']
    assert client.get('/v2/products/missing/changes').status_code==404


def test_costs_for_many_products(client):
    with Session(app.state.engine) as db:
        a=SKU(tenant_id='demo',code='9900000101',name='Себестоимость А',category='Печенье',brand='Б',stock=0,price=Decimal(0),cost=Decimal(0),channels=[],status='active')
        b=SKU(tenant_id='demo',code='9900000102',name='Себестоимость Б',category='Печенье',brand='Б',stock=0,price=Decimal(0),cost=Decimal(0),channels=[],status='draft')
        db.add_all([a,b]);db.commit();ids=(a.id,b.id)
    login(client);r=client.get('/v2/products/costs');assert r.status_code==200,r.text
    data=r.json();rows={i['id']:i for i in data['items']}
    assert rows[ids[0]]['cost'] is None and data['missing']>=2 and data['can_edit']
    assert rows[ids[0]]['dated'] is False and rows[ids[0]]['cost_since'] is None and data['today']
    # A draft (a new product) is listed too; products without cost come first.
    assert all(i['cost'] is None for i in data['items'][:data['missing']])
    r=client.post('/v2/products/costs',json={'items':[{'id':ids[0],'version':rows[ids[0]]['version'],'cost':'41.5'},
                                                     {'id':ids[1],'version':rows[ids[1]]['version']+5,'cost':'10'}]})
    assert r.status_code==200,r.text
    assert r.json()['saved']==1 and r.json()['failed']==[{'id':ids[1],'message':'Товар изменился. Обновите страницу'}]
    rows={i['id']:i for i in client.get('/v2/products/costs').json()['items']}
    assert Decimal(rows[ids[0]]['cost'])==Decimal('41.5') and rows[ids[1]]['cost'] is None
    assert client.get(f'/v2/products/{ids[0]}/changes').json()['items'][0]['text']=='Изменена себестоимость'
    assert client.post('/v2/products/costs',json={'items':[{'id':ids[1],'version':1,'cost':'0'}]}).status_code==422
    # Cost is finance: a buyer has no access; finance may set it.
    login(client,'buyer');assert client.get('/v2/products/costs').status_code==403
    login(client,'finance');assert client.get('/v2/products/costs').json()['can_edit']


def test_product_notes_thread(client):
    from uuid import uuid4
    with Session(app.state.engine) as db:
        sku_id=db.scalar(select(SKU.id).where(SKU.tenant_id=='demo',SKU.status=='active'))
    login(client,'buyer')
    r=client.post('/discussions/product/'+sku_id,json={'text':'Поставщик меняет упаковку с ноября','request_id':str(uuid4())});assert r.status_code==201,r.text
    login(client);page=client.get('/discussions/product/'+sku_id).json()
    assert page['items'][-1]['text']=='Поставщик меняет упаковку с ноября' and page['unread_count']>=1
    assert client.post(f'/discussions/product/{sku_id}/read',json={'last_message_id':page['items'][-1]['id']}).json()=={'ok':True}
    assert client.get('/discussions/product/'+sku_id).json()['unread_count']==0
    assert client.get('/discussions/objects/product/'+sku_id).json()['id']==sku_id
    assert client.get('/discussions/product/missing').status_code==404
    # A viewer reads the notes but does not write.
    login(client,'viewer');assert client.get('/discussions/product/'+sku_id).status_code==200
    assert client.post('/discussions/product/'+sku_id,json={'text':'X','request_id':str(uuid4())}).status_code==403


def test_category_and_brand_for_ticked_products(client):
    with Session(app.state.engine) as db:
        rows=[SKU(tenant_id='demo',code=f'99000002{i}',name=f'Массовая правка {i}',category='Печенье',brand='Старый',stock=0,price=Decimal(0),cost=Decimal(0),channels=[],status='active') for i in range(3)]
        db.add_all(rows);db.commit();ids=[r.id for r in rows]
    login(client)
    r=client.post('/v2/products/fill',json={'sku_ids':ids[:2],'category':'Печенье овсяное'});assert r.status_code==200,r.text
    assert r.json()=={'changed':2,'found':2}
    with Session(app.state.engine) as db:
        assert [db.get(SKU,i).category for i in ids]==['Печенье овсяное','Печенье овсяное','Печенье'] and db.get(SKU,ids[0]).brand=='Старый'
    assert client.get(f'/v2/products/{ids[0]}/changes').json()['items'][0]['lines']==['Категория: Печенье → Печенье овсяное']
    assert client.post('/v2/products/fill',json={'sku_ids':ids,'category':' ','brand':''}).status_code==422
    login(client,'buyer');assert client.post('/v2/products/fill',json={'sku_ids':ids,'brand':'X'}).status_code==403


def test_archive_and_restore_ticked_products(client):
    with Session(app.state.engine) as db:
        rows=[SKU(tenant_id='demo',code=f'99000003{i}',name=f'Архив {i}',category='Печенье',brand='Б',stock=0,price=Decimal(0),cost=Decimal(0),channels=[],status='active') for i in range(2)]
        db.add_all(rows);db.flush();ids=[r.id for r in rows]
        from apps.api.services.operations import exception_task
        rule_task=exception_task(db,'demo','v2.s2',ids[0]+':acc','Нет в наличии: Архив 0','logistician');db.commit();rule_task_id=rule_task.id
    login(client)
    manual=client.post(f'/v2/products/{ids[0]}/tasks',json={'title':'Распродать остаток','role':'buyer','priority':'normal','due_days':5}).json()
    schedule=client.post('/v2/tasks/schedules',json={'title':'Проверить остаток','role':'logistician','every':'day','sku_id':ids[0]}).json()
    assert client.post('/v2/products/archive',json={'sku_ids':ids}).json()=={'changed':2}
    # The rule task would never close by itself: cancelled. The manual one stays; the schedule stops.
    rule=client.get('/v2/tasks/'+rule_task_id).json();assert rule['status']=='cancelled' and rule['history'][-1]['how']=='отменена: товар убран в архив'
    assert client.get('/v2/tasks/'+manual['id']).json()['status']=='open'
    assert next(s for s in client.get('/v2/tasks/schedules?sku_id='+ids[0]).json()['items'] if s['id']==schedule['id'])['active'] is False
    assert client.post('/v2/products/archive',json={'sku_ids':ids}).json()=={'changed':0}
    assert not {p['id'] for p in client.get('/v2/products?limit=1000').json()['items']} & set(ids)
    assert client.get(f'/v2/products/{ids[0]}/changes').json()['items'][0]['text']=='Убран в архив'
    assert client.post('/v2/products/archive',json={'sku_ids':ids[:1],'restore':True}).json()=={'changed':1}
    with Session(app.state.engine) as db:
        assert [db.get(SKU,i).status for i in ids]==['draft','archived']
    login(client,'buyer');assert client.post('/v2/products/archive',json={'sku_ids':ids}).status_code==403


def test_product_supplier_orders(client):
    from datetime import date, timedelta
    from apps.api.workspace_models import PurchaseOrder, Supplier
    with Session(app.state.engine) as db:
        sku_id=db.scalar(select(SKU.id).where(SKU.tenant_id=='demo',SKU.status=='active').order_by(SKU.code.desc()))
        supplier=Supplier(tenant_id='demo',name='ООО Тест-Поставщик',country='Россия',language='ru',lead_days=14,moq=1,pack_size=1);db.add(supplier);db.flush()
        db.add_all([PurchaseOrder(tenant_id='demo',supplier_id=supplier.id,sku_id=sku_id,quantity=120,unit_cost=Decimal('50'),expected_on=date.today()+timedelta(days=5),status='in_transit'),
                    PurchaseOrder(tenant_id='demo',supplier_id=supplier.id,sku_id=sku_id,quantity=40,unit_cost=Decimal('50'),expected_on=date.today()-timedelta(days=3),status='approved'),
                    PurchaseOrder(tenant_id='demo',supplier_id=supplier.id,sku_id=sku_id,quantity=10,unit_cost=Decimal('50'),expected_on=date.today(),status='cancelled')])
        db.commit()
    login(client);r=client.get(f'/v2/products/{sku_id}/orders');assert r.status_code==200,r.text
    d=r.json();mine=[o for o in d['coming'] if o['supplier']=='ООО Тест-Поставщик']
    assert [(o['status_name'],o['quantity'],o['late']) for o in mine]==[('Согласован',40,True),('В пути',120,False)] and d['coming_units']>=160
    assert client.get('/v2/products/missing/orders').status_code==404
