"""Team processes: steps with responsible roles; a launch sets one task per step."""
from datetime import date,timedelta
from test_api import client,login


def screen(client):
    r=client.get('/v2/team/processes');assert r.status_code==200,r.text
    return r.json()


def body(**kw):
    return {'title':'Поставка на склад WB','purpose':'Товар доезжает до склада вовремя','trigger':'Когда запаса меньше чем на 3 недели','owner_role':'logistician',
            'steps':[{'key':'s1','title':'Решить, что и сколько везти','role':'buyer','days':1,'note':'По рекомендациям закупок','checklist':['Проверить остатки']},
                     {'key':'s2','title':'Создать поставку в кабинете','role':'logistician','days':2},
                     {'key':'s3','title':'Отгрузить и отметить','role':'logistician','days':0,'checklist':['Накладная','Фото паллет']}],**kw}


def test_process_launch_sets_tasks_in_sequence_and_stop_cancels_open_ones(client):
    login(client)
    r=client.post('/v2/team/processes',json=body());assert r.status_code==201,r.text
    pid=r.json()['id'];p=next(i for i in screen(client)['items'] if i['id']==pid)
    assert p['days']==3 and p['owner_name']=='Логист' and p['steps'][0]['role_name']=='Закупщик' and p['can_launch']
    start=date.today()
    r=client.post(f'/v2/team/processes/{pid}/runs',json={'version':p['version'],'title':'Мюсли, октябрь','start_on':start.isoformat()});assert r.status_code==201,r.text
    tasks=r.json()['tasks'];assert len(tasks)==3
    run=next(i for i in screen(client)['items'] if i['id']==pid)['running'][0]
    assert [s['due_on'] for s in run['steps']]==[(start+timedelta(days=d)).isoformat() for d in (1,3,3)]
    assert run['state']=='running' and run['done']==0 and run['current']==0 and [s['role'] for s in run['steps']]==['buyer','logistician','logistician']
    task=client.get(f'/v2/tasks/{tasks[1]}').json()
    assert task['title']=='Создать поставку в кабинете · Мюсли, октябрь' and task['role']=='logistician'
    facts={f['label']:f['value'] for f in task['context']['facts']}
    assert facts['Шаг']=='2 из 3' and facts['Предыдущий шаг'].startswith('Решить, что и сколько везти')
    first=client.get(f'/v2/tasks/{tasks[0]}').json();assert first['context']['quote']=='По рекомендациям закупок' and first['checklist'][0]['label']=='Проверить остатки'
    r=client.post(f"/v2/team/process-runs/{run['id']}/cancel",json={'version':run['version']});assert r.status_code==200,r.text
    p=next(i for i in screen(client)['items'] if i['id']==pid)
    assert not p['running'] and p['finished'][0]['state']=='cancelled' and {s['status'] for s in p['finished'][0]['steps']}=={'cancelled'}
    # The process changes; the launch keeps the steps it was started with.
    r=client.put(f'/v2/team/processes/{pid}',json=body(version=p['version'],steps=body()['steps'][:1]));assert r.status_code==200,r.text
    p=next(i for i in screen(client)['items'] if i['id']==pid);assert len(p['steps'])==1 and p['finished'][0]['total']==3
    r=client.put(f'/v2/team/processes/{pid}',json=body(version=p['version']-1));assert r.status_code==409


def test_process_rights_and_validation(client):
    login(client)
    assert client.post('/v2/team/processes',json=body(owner_role='nobody')).status_code==422
    steps=body()['steps'];steps[1]['key']='s1'
    assert client.post('/v2/team/processes',json=body(steps=steps)).status_code==422
    pid=client.post('/v2/team/processes',json=body()).json()['id']
    login(client,'logistician');p=next(i for i in screen(client)['items'] if i['id']==pid)
    assert not screen(client)['can']['write'] and p['can_launch']
    assert client.post('/v2/team/processes',json=body()).status_code==403
    r=client.post(f'/v2/team/processes/{pid}/runs',json={'version':p['version'],'title':'Хлебцы','start_on':date.today().isoformat()});assert r.status_code==201,r.text
    login(client,'buyer');p=next(i for i in screen(client)['items'] if i['id']==pid)
    assert not p['can_launch'] and p['running'][0]['title']=='Хлебцы'
    assert client.post(f'/v2/team/processes/{pid}/runs',json={'version':p['version'],'title':'Ещё','start_on':date.today().isoformat()}).status_code==403


def test_process_step_points_to_a_knowledge_document(client):
    login(client)
    r=client.post('/knowledge',json={'code':'kb-shipment-'+date.today().isoformat(),'title':'Как собрать поставку','owner':'Логист','source_ref':'Опыт склада','effective_from':date.today().isoformat(),
        'review_on':(date.today()+timedelta(days=90)).isoformat(),'access_roles':['logistician','head'],'sections':[{'key':'s1','title':'Порядок','text':'Сначала маркировка.'}]})
    assert r.status_code in (200,201),r.text
    code='kb-shipment-'+date.today().isoformat()
    steps=body()['steps'];steps[1]['doc']=code
    pid=client.post('/v2/team/processes',json=body(steps=steps)).json()['id']
    d=screen(client);p=next(i for i in d['items'] if i['id']==pid)
    assert p['steps'][1]['doc_title']=='Как собрать поставку' and {'code':code,'title':'Как собрать поставку'} in d['docs']
    tasks=client.post(f'/v2/team/processes/{pid}/runs',json={'version':p['version'],'title':'Батончики','start_on':date.today().isoformat()}).json()['tasks']
    facts={f['label']:f['value'] for f in client.get(f'/v2/tasks/{tasks[1]}').json()['context']['facts']}
    assert facts['Инструкция']=='«Как собрать поставку» — Команда → База знаний'
    steps[0]['doc']='no-such-doc'
    assert client.post('/v2/team/processes',json=body(steps=steps)).status_code==422
