from uuid import uuid4
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Task, Approval, Notification, now
from apps.api.discussion_models import DiscussionMessage
from test_api import client, login

def task(client):
    return client.post('/tasks', json={'title':'Обсудить новую поставку','role':'buyer'}).json()

def message(text='Уточните дату поставки', request_id=None):
    return {'text':text,'request_id':request_id or str(uuid4())}

def test_persistent_idempotent_messages_and_role_notification(client):
    login(client); row=task(client); payload=message()
    path='/discussions/task/'+row['id']
    first=client.post(path,json=payload)
    assert first.status_code==201,first.text
    assert client.post(path,json=payload).json()['id']==first.json()['id']
    assert client.post(path,json={**payload,'text':'Другой текст'}).status_code==409
    assert client.get(path).json()['items'][0]['text']==payload['text']
    assert client.get('/discussions/objects/task/'+row['id']).json()['version']==1
    login(client,'buyer')
    assert client.get(path).status_code==200
    notices=client.get('/notifications').json()
    assert any(n['kind']=='task.discussion' and n['object_ref']==row['id'] and n['event_count']==1 for n in notices)
    login(client)
    assert client.post(path,json=message('Вторая реплика')).status_code==201
    login(client,'buyer')
    notice=next(n for n in client.get('/notifications').json() if n['kind']=='task.discussion')
    assert notice['event_count']==2

def test_discussion_reuses_object_acl_and_read_only_role(client):
    login(client); row=task(client); path='/discussions/task/'+row['id']
    login(client,'designer')
    assert client.get(path).status_code==404
    assert client.post(path,json=message()).status_code==404
    assert client.get('/discussions/objects/task/'+row['id']).status_code==404
    login(client,'viewer')
    assert client.get(path).status_code==200
    assert client.post(path,json=message()).status_code==403
    login(client)
    assert client.post(path,json=message('   ')).status_code==422
    assert client.post(path,json=message('x'*4001)).status_code==422
    assert client.post('/discussions/channel/unknown',json=message()).status_code==422

def test_other_tenant_messages_and_cursor_are_not_visible(client):
    login(client); row=task(client)
    with Session(app.state.engine) as db:
        foreign=Task(tenant_id='other',title='Hidden',role='buyer',due_at=now());db.add(foreign);db.flush();foreign_id=foreign.id
        hidden=DiscussionMessage(tenant_id='other',object_type='task',object_id=row['id'],actor='other',actor_label='Hidden',text='Private',request_id=str(uuid4()))
        db.add(hidden);db.commit();hidden_id=hidden.id
    assert client.get('/discussions/task/'+foreign_id).status_code==404
    assert client.get('/discussions/task/'+row['id']).json()['items']==[]
    assert client.get('/discussions/task/'+row['id'],params={'before':hidden_id}).status_code==422

def test_approval_discussion_cannot_make_a_decision(client):
    login(client)
    template=client.get('/approval-templates').json()[0]
    row=client.post('/approvals',json={'title':'Обсудить решение команды','template_id':template['id']}).json()
    path='/discussions/approval/'+row['id']
    assert client.post(path,json=message()).status_code==201
    assert client.get('/discussions/objects/approval/'+row['id']).json()['status']=='pending'
    with Session(app.state.engine) as db:
        approval=db.get(Approval,row['id']);assert approval.status=='pending' and approval.version==1
    login(client,'designer')
    assert client.get(path).status_code==404

def test_previous_messages_are_bounded_and_in_chronological_order(client):
    login(client);row=task(client)
    with Session(app.state.engine) as db:
        for index in range(55):
            db.add(DiscussionMessage(tenant_id='demo',object_type='task',object_id=row['id'],actor='fixture',actor_label='Author',text=str(index),request_id=str(uuid4())))
        db.commit()
    page=client.get('/discussions/task/'+row['id']).json()
    assert len(page['items'])==50 and page['has_more']
    older=client.get('/discussions/task/'+row['id'],params={'before':page['next_before']}).json()
    assert len(older['items'])==5 and not older['has_more']
    assert not (set(item['id'] for item in older['items']) & set(item['id'] for item in page['items']))


def test_personal_read_markers_are_independent_and_cannot_move_backwards(client):
    from apps.api.security import actor
    login(client); row=task(client); path='/discussions/task/'+row['id']
    first=client.post(path,json=message('Первое сообщение')).json()
    second=client.post(path,json=message('Второе сообщение')).json()
    current={'id':'employee-one','tenant_id':'demo','roles':['buyer']}
    app.dependency_overrides[actor]=lambda: current
    assert client.get(path).json()['unread_count']==2
    assert client.post(path+'/read',json={'last_message_id':second['id']}).status_code==200
    assert client.get(path).json()['unread_count']==0
    assert client.post(path+'/read',json={'last_message_id':first['id']}).status_code==200
    assert client.get(path).json()['unread_count']==0
    current['id']='employee-two'
    assert client.get(path).json()['unread_count']==2
    current['roles']=['designer']
    assert client.post(path+'/read',json={'last_message_id':second['id']}).status_code==404
    app.dependency_overrides.clear()
