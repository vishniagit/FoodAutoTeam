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
