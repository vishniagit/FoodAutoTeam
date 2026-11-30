from uuid import uuid4
from apps.api.main import app
from test_api import client, login

def task(client):
    return client.post('/v3/tasks', json={'title':'Обсудить новую поставку','role':'buyer'}).json()

def message(text='Уточните дату поставки', request_id=None):
    return {'text':text,'request_id':request_id or str(uuid4())}

def test_unread_count_is_personal_and_hidden_for_inaccessible_tasks(client):
    from apps.api.security import actor

    login(client)
    row = task(client)
    path = '/v3/team/discussions/task/' + row['id']
    assert client.post(path, json=message('Первое сообщение')).status_code == 201
    assert client.post(path, json=message('Второе сообщение')).status_code == 201
    assert client.get(path).json()['data']['unread_count'] == 0

    current = {'id': 'employee-one', 'tenant_id': 'demo', 'roles': ['buyer']}
    app.dependency_overrides[actor] = lambda: current
    assert client.get(path).json()['data']['unread_count'] == 2
    current['roles'] = ['designer']
    assert client.get(path).status_code == 404
