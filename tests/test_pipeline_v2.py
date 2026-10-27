"""New products from idea to a draft product, on one screen."""
from uuid import uuid4
from test_api import client,login


def stage(client,title):
    return next(i for i in client.get('/v2/products/pipeline').json()['items'] if i['title']==title)


def test_new_product_pipeline_from_idea_to_draft(client):
    login(client)
    idea=client.post('/ideas',json={'title':'Пастила яблочная тест','concept':'Пастила без сахара в дорожной упаковке','price':'300','cost':'90'}).json()
    item=stage(client,'Пастила яблочная тест')
    assert item['stage']=='idea' and item['next']=='Отправить на комитет' and item['margin_ok']
    idea=client.patch(f"/ideas/{idea['id']}",json={'version':idea['version'],'action':'submit','reason':''}).json()
    assert stage(client,'Пастила яблочная тест')['stage']=='committee'
    r=client.patch(f"/ideas/{idea['id']}",json={'version':idea['version'],'action':'approve','reason':'Берём в работу'});assert r.status_code==200,r.text
    idea=r.json();item=stage(client,'Пастила яблочная тест')
    assert item['stage']=='approved' and item['next']=='Подготовить заявку на запуск'
    body={'idea_id':idea['id'],'idea_version':idea['version'],'source_note':'Решение комитета идей','price_source_ref':'Расчёт комитета','cost_source_ref':'Расчёт комитета',
          'idempotency_key':str(uuid4()),'product':{'code':'PAST-T1','name':'Пастила яблочная тест','category':'Пастила','brand':'SLIM TEAM','price':'300','cost':'90','channels':['WB'],'stock':0}}
    r=client.post('/sku-launch/requests',json=body);assert r.status_code in (200,201),r.text
    req=r.json();item=stage(client,'Пастила яблочная тест')
    assert item['kind']=='request' and item['next']=='Одобрить заявку'
    pipe=client.get('/v2/products/pipeline').json()
    assert not any(i['kind']=='idea' and i['id']==idea['id'] for i in pipe['items'])
    for action in ('approve','create_draft'):
        req=client.post(f"/sku-launch/requests/{req['id']}/actions",json={'version':req['version'],'action':action,'reason':'Готово к запуску','idempotency_key':str(uuid4())})
        assert req.status_code in (200,201),req.text;req=req.json()
    item=stage(client,'Пастила яблочная тест')
    assert item['kind']=='draft' and item['code']=='PAST-T1' and item['total']==7 and item['done']==1
    checks={c['label']:c for c in item['checks']}
    assert checks['Себестоимость']['done'] and not checks['Штрихкод EAN']['done'] and checks['Связи с 1С и площадками']['value']=='нет: 1С, WB'
    assert item['next']=='Образец от поставщика: не заказан'
    assert pipe['can']=={'ideas':True,'decide':True,'launch':True}
    # Ideas are for product people; a buyer does not see the pipeline.
    login(client,'buyer');assert client.get('/v2/products/pipeline').status_code==403


def test_ideas_registry_scores_and_recalculating_a_draft(client):
    login(client)
    idea=client.post('/ideas',json={'title':'Чипсы яблочные тест','concept':'Яблочные чипсы без сахара','price':'200','cost':'120',
                                    'components':{'demand_growth':'0.8','fit':'1','season_risk':'0.5'}}).json()
    reg=client.get('/v2/products/ideas').json()
    row=next(i for i in reg['items'] if i['id']==idea['id'])
    factors={f['key']:f for f in row['factors']}
    assert row['score']=='35.00' and factors['demand_growth']['points']=='20.00' and factors['season_risk']['points']=='-10.00'
    assert not row['margin_ok'] and row['margin']=='10' and row['status_label']=='Черновик' and reg['can']=={'edit':True,'decide':True}
    body={'version':row['version'],'title':'Чипсы яблочные тест','concept':'Яблочные чипсы без сахара, 40 г','price':'250','cost':'90','fees_pct':'30','min_margin_pct':'20',
          'components':{'demand_growth':'0.8','competition':'0.4','margin':'0.6','fit':'1','social':'0.2','season_risk':'0.5'}}
    r=client.put(f"/v2/products/ideas/{idea['id']}",json=body);assert r.status_code==200,r.text
    row=r.json();assert row['margin_ok'] and row['margin']=='34' and row['profit']=='85' and row['version']==idea['version']+1 and row['score']=='56.00'
    assert client.put(f"/v2/products/ideas/{idea['id']}",json=body).status_code==409
    assert client.put(f"/v2/products/ideas/{idea['id']}",json={**body,'version':row['version'],'components':{'fit':'1.5'}}).status_code==422
    audit=[a for a in client.get('/audit').json() if a['action']=='idea.updated']
    assert audit and audit[0]['detail']['after']['price']=='250.00' and 'title' not in audit[0]['detail']['after']
    sent=client.patch(f"/ideas/{idea['id']}",json={'version':row['version'],'action':'submit','reason':''}).json()
    r=client.put(f"/v2/products/ideas/{idea['id']}",json={**body,'version':sent['version']});assert r.status_code==422
    client.patch(f"/ideas/{idea['id']}",json={'version':sent['version'],'action':'reject','reason':'Сезонный товар'})
    again=client.post('/ideas',json={'title':'чипсы яблочные тест ','concept':'Повторная попытка','price':'250','cost':'90'}).json()
    reg=client.get('/v2/products/ideas').json()
    old=next(i for i in reg['items'] if i['id']==idea['id']);new=next(i for i in reg['items'] if i['id']==again['id'])
    assert old['status_label']=='Отклонена' and old['reason']=='Сезонный товар' and new['rejected_before']==1
    login(client,'buyer');assert client.get('/v2/products/ideas').status_code==403
