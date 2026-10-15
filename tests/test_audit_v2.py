"""The action log in words: people first, areas, search, rights."""
from uuid import uuid4
from test_api import client,login


def test_audit_log_in_words(client):
    login(client)
    name='Журнал поставщик '+uuid4().hex[:4]
    assert client.post('/suppliers',json={'name':name,'country':'Россия'}).status_code==201
    client.post('/tasks',json={'title':'Проверить журнал','role':'buyer','due_days':2})
    r=client.get('/v2/settings/audit');assert r.status_code==200,r.text
    d=r.json();sup=next(i for i in d['items'] if i['action']=='supplier.created' and name in i['facts'])
    assert sup['text']=='Добавил поставщика' and sup['who']=='Руководитель (демо)' and sup['area_name']=='Закупки и склад' and sup['person']
    assert all(i['person'] for i in d['items'])
    r=client.get('/v2/settings/audit',params={'area':'tasks'}).json();assert r['items'] and all(i['area']=='tasks' for i in r['items'])
    r=client.get('/v2/settings/audit',params={'q':name.split()[-1]}).json();assert [i['action'] for i in r['items']]==['supplier.created']
    assert client.get('/v2/settings/audit',params={'before':'не дата'}).status_code==422
    assert client.get('/v2/settings/audit',params={'before':sup['at']}).status_code==200
    login(client,'buyer');assert client.get('/v2/settings/audit').status_code==403
