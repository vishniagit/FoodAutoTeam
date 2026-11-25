"""Task queue by due date, with the product and the screen each task is about."""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from apps.api.main import app
from apps.api.models import SKU,Task,now
from apps.api.services.operations import exception_task, resolve_task


def test_queue_buckets_product_link_and_history(client):
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'))
        exception_task(db,'demo','v2.s3',sku.id,'Продажи упали: '+sku.name,'marketplace_manager')
        exception_task(db,'demo','v2.s2',sku.id+':acc','Нет в наличии: '+sku.name,'logistician')
        db.flush()
        late=db.scalar(select(Task).where(Task.source=='v2.s2',Task.object_ref==sku.id+':acc'));late.due_at=now()-timedelta(days=3)
        resolve_task(db,'demo','v2.s3',sku.id)
        db.commit();sku_id,name,late_id=sku.id,sku.name,late.id
    login(client);r=client.get('/v2/tasks');assert r.status_code==200,r.text
    data=r.json();item=next(i for i in data['items'] if i['id']==late_id)
    assert item['bucket']=='overdue' and item['overdue_days']>=2 and data['buckets']['overdue']>=1
    assert item['product']['id']==sku_id and item['product']['name']==name
    assert item['href']==f'/products/{sku_id}/stock' and item['source_name'].startswith('S2') and item['next']=='in_progress'
    # The same product's other open task is shown on the task page.
    other=client.post(f'/v2/products/{sku_id}/tasks',json={'title':'Проверить поставку','role':'logistician','priority':'normal','due_days':2}).json()
    related=client.get('/v2/tasks/'+late_id).json()['related']
    assert other['id'] in [r['id'] for r in related] and all(r['id']!=late_id for r in related)
    assert any(s['key']=='v2.s2' for s in data['sources'])
    closed=client.get('/v2/tasks?closed=true').json()
    done=next(i for i in closed['items'] if i['source']=='v2.s3' and i['product'] and i['product']['id']==sku_id)
    assert done['status']=='done' and done['closed_how']=='сама: причины больше нет' and done['bucket'] is None
    detail=client.get('/v2/tasks/'+done['id']).json()
    assert [h['how'] for h in detail['history']]==['создана правилом','закрылась сама: причины больше нет'] and detail['href']==f'/products/{sku_id}/sales'
    # A role sees only its own queue.
    login(client,'buyer');assert all(i['role']=='buyer' for i in client.get('/v2/tasks').json()['items'])


def test_product_tasks_include_reviews_and_recently_resolved(client):
    from apps.api.workspace_models import Review
    with Session(app.state.engine) as db:
        sku=db.scalars(select(SKU).where(SKU.tenant_id=='demo')).all()[1]
        review=Review(tenant_id='demo',source_id='r-test',channel='WB',sku_id=sku.id,text='Плохо',rating=1,status='new',safety_flag=False)
        db.add(review);db.flush()
        exception_task(db,'demo','v2.s6',review.id,'Ответить на отзыв 1★','marketplace_manager')
        exception_task(db,'demo','v2.s3',sku.id,'Продажи упали: '+sku.name,'marketplace_manager')
        db.flush();resolve_task(db,'demo','v2.s3',sku.id)
        exception_task(db,'demo','v2.s2','another:acc','Чужой товар','logistician')
        db.commit();sku_id=sku.id;review_id=review.id
    login(client);r=client.get(f'/v2/products/{sku_id}/tasks');assert r.status_code==200,r.text
    data=r.json()
    assert [t['source'] for t in data['open']]==['v2.s6'] and data['open'][0]['href']=='/sales/reviews/drafts?review='+review_id
    assert data['closed_total']>=1 and data['closed'][0]['source']=='v2.s3' and data['closed'][0]['closed_how']=='сама: причины больше нет'
    assert client.get('/v2/products/missing/tasks').status_code==404


def test_registry_flags_and_filters_products_with_open_problems(client):
    with Session(app.state.engine) as db:
        first,second=db.scalars(select(SKU).where(SKU.tenant_id=='demo',SKU.status=='active').order_by(SKU.name)).all()[:2]
        exception_task(db,'demo','v2.s2',first.id+':acc','Нет в наличии: '+first.name,'logistician')
        exception_task(db,'demo','v2.s2',first.id+':acc2','Нет в наличии: '+first.name,'logistician')
        exception_task(db,'demo','v2.s3',second.id,'Продажи упали: '+second.name,'marketplace_manager')
        db.commit();first_id,second_id=first.id,second.id
    login(client);page=client.get('/v2/products?limit=1000').json()
    flags={p['id']:p['attention'] for p in page['items']}
    assert flags[first_id]==[{'key':'stock','label':'Нет на площадке','tone':'error','count':2}] and flags[second_id][0]['key']=='sales'
    stock=client.get('/v2/products?problem=stock&limit=1000').json()
    assert first_id in {p['id'] for p in stock['items']} and second_id not in {p['id'] for p in stock['items']}
    assert {first_id,second_id}<={p['id'] for p in client.get('/v2/products?problem=any&limit=1000').json()['items']}
    kinds={k['key']:k['count'] for k in client.get('/v2/products/attention').json()['kinds']}
    assert kinds['stock']>=1 and kinds['sales']>=1
    # An unknown kind of problem is rejected.
    assert client.get('/v2/products?problem=bogus').status_code==422


def test_task_set_from_product_card(client):
    with Session(app.state.engine) as db:
        sku_id=db.scalars(select(SKU).where(SKU.tenant_id=='demo')).all()[2].id
    login(client,'product_manager')
    r=client.post(f'/v2/products/{sku_id}/tasks',json={'title':'Обновить фото упаковки','role':'designer','due_days':3})
    assert r.status_code==201,r.text
    login(client);data=client.get(f'/v2/products/{sku_id}/tasks').json()
    task=next(t for t in data['open'] if t['id']==r.json()['id'])
    assert task['source_name']=='Поставлена вручную' and task['href']==f'/products/{sku_id}'
    detail=client.get('/v2/tasks/'+task['id']).json()
    assert detail['product']['id']==sku_id and detail['history'][0]['how']=='поставлена вручную'
    # A buyer sets tasks only for their own role; a missing product is 404.
    login(client,'buyer')
    assert client.post(f'/v2/products/{sku_id}/tasks',json={'title':'Чужая роль','role':'designer'}).status_code==403
    assert client.post('/v2/products/missing/tasks',json={'title':'Нет товара','role':'buyer'}).status_code==404


def test_registry_export_matches_the_filtered_view(client):
    with Session(app.state.engine) as db:
        sku=db.scalars(select(SKU).where(SKU.tenant_id=='demo',SKU.status=='active').order_by(SKU.name)).all()[3]
        exception_task(db,'demo','v2.s3',sku.id,'Продажи упали: '+sku.name,'marketplace_manager')
        db.commit();name=sku.name
    login(client);r=client.get('/v2/products/export?problem=sales');assert r.status_code==200,r.text
    assert r.headers['content-type'].startswith('text/csv') and 'attachment' in r.headers['content-disposition']
    lines=r.content.decode('utf-8-sig').splitlines()
    assert lines[0].startswith('Артикул;Товар;') and 'Выручка, руб.' in lines[0]
    assert any(name in l and 'Падают продажи' in l for l in lines[1:])
    login(client,'buyer');assert 'Выручка' not in client.get('/v2/products/export').content.decode('utf-8-sig').splitlines()[0]


def test_same_task_for_several_products(client):
    with Session(app.state.engine) as db:
        ids=[s.id for s in db.scalars(select(SKU).where(SKU.tenant_id=='demo')).all()[:3]]
    login(client,'product_manager')
    r=client.post('/v2/products/tasks',json={'sku_ids':ids+[ids[0]],'title':'Проверить состав на упаковке','role':'designer'})
    assert r.status_code==201,r.text
    assert r.json()['created']==3
    login(client)
    for sku_id in ids:assert any(t['title']=='Проверить состав на упаковке' for t in client.get(f'/v2/products/{sku_id}/tasks').json()['open'])
    assert client.post('/v2/products/tasks',json={'sku_ids':[ids[0],'missing'],'title':'Нет товара','role':'designer'}).status_code==404
    login(client,'buyer');assert client.post('/v2/products/tasks',json={'sku_ids':ids,'title':'Чужая роль','role':'designer'}).status_code==403


def test_task_page_explains_why_from_the_source(client):
    from apps.api.workspace_models import Review
    with Session(app.state.engine) as db:
        sku=db.scalars(select(SKU).where(SKU.tenant_id=='demo')).all()[0]
        review=Review(tenant_id='demo',source_id='r-why',channel='WB',sku_id=sku.id,text='Пришла мятая коробка',rating=2,status='new',safety_flag=True)
        db.add(review);db.flush()
        task=exception_task(db,'demo','v2.s6',review.id,'Ответить на отзыв 2★','marketplace_manager')
        db.commit();task_id=task.id
    login(client);context=client.get('/v2/tasks/'+task_id).json()['context']
    assert context['quote']=='Пришла мятая коробка'
    facts={f['label']:f['value'] for f in context['facts']}
    assert facts['Оценка']=='2 из 5 ★' and 'безопасность' in facts['Внимание']
    # Another role's task is not visible at all.
    login(client,'logistician');assert client.get('/v2/tasks/'+task_id).status_code==404


def test_task_due_date_and_assignee_from_the_task_page(client):
    from zoneinfo import ZoneInfo
    from apps.api.workspace_models import Employee
    with Session(app.state.engine) as db:
        worker=Employee(tenant_id='demo',name='Анна Логист',roles=['logistician'],active=True);db.add(worker);db.commit();worker_id=worker.id
    login(client);task=client.post('/tasks',json={'title':'Сверить остатки','role':'logistician','due_days':1}).json()
    detail=client.get('/v2/tasks/'+task['id']).json()
    assert detail['can_reschedule'] and any(p['id']==worker_id for p in detail['assignees'])
    today=now().astimezone(ZoneInfo('Europe/Moscow')).date();later=today+timedelta(days=5)
    r=client.put(f"/v2/tasks/{task['id']}/due",json={'due_on':later.isoformat(),'version':detail['version']});assert r.status_code==200,r.text
    moved=r.json();assert moved['due_on']==later.isoformat() and moved['bucket'] in ('week','later')
    assert moved['history'][-1]['to']==f'Срок перенесён на {later:%d.%m.%Y}' and moved['history'][-1]['how'].startswith('вручную')
    # A stale version, a past date and a date over a year away are refused.
    assert client.put(f"/v2/tasks/{task['id']}/due",json={'due_on':later.isoformat(),'version':detail['version']}).status_code==409
    for bad in (today-timedelta(days=1),today+timedelta(days=400)):
        assert client.put(f"/v2/tasks/{task['id']}/due",json={'due_on':bad.isoformat(),'version':moved['version']}).status_code==422
    r=client.put(f"/tasks/{task['id']}/assignment",json={'version':moved['version'],'employee_id':worker_id});assert r.status_code==200,r.text
    detail=client.get('/v2/tasks/'+task['id']).json()
    assert detail['assignee_id']==worker_id and detail['history'][-1]['to']=='Исполнитель: Анна Логист'
    # Someone without the task's role cannot move it; a closed task keeps its date.
    login(client,'buyer');assert client.put(f"/v2/tasks/{task['id']}/due",json={'due_on':later.isoformat(),'version':detail['version']}).status_code==404
    login(client);done=client.patch('/tasks/'+task['id'],json={'status':'cancelled','version':detail['version']}).json()
    closed=client.get('/v2/tasks/'+task['id']).json();assert not closed['can_reschedule'] and closed['assignees']==[]
    assert client.put(f"/v2/tasks/{task['id']}/due",json={'due_on':later.isoformat(),'version':done['version']}).status_code==422


def test_recurring_tasks_set_by_schedule(client, monkeypatch, moscow_instant):
    from datetime import date, datetime as dt
    from types import SimpleNamespace
    from apps.api.services import recurring_v2
    from apps.api.workspace_v2_models import WorkspaceTaskSchedule as Schedule
    monkeypatch.setattr(recurring_v2, 'now', lambda: moscow_instant)
    month = lambda d, day: recurring_v2.on_or_after(SimpleNamespace(every='month', monthday=d, weekday=None), day)
    assert month(5, date(2026, 1, 20)) == date(2026, 2, 5) and month(5, date(2026, 12, 20)) == date(2027, 1, 5) and month(5, date(2026, 3, 5)) == date(2026, 3, 5)
    with Session(app.state.engine) as db:
        sku_id=db.scalar(select(SKU.id).where(SKU.tenant_id=='demo',SKU.status=='active'))
    login(client)
    today=recurring_v2.today()
    r=client.post('/v2/tasks/schedules',json={'title':'Сверить остатки на складе','role':'logistician','every':'week','weekday':today.weekday(),'due_days':1,'sku_id':sku_id,'steps':['Сверить остатки',' ','Отправить закупщику']})
    assert r.status_code==201,r.text
    weekly=r.json();assert weekly['next_on']==today.isoformat() and weekly['described'].startswith('кажд')
    daily=client.post('/v2/tasks/schedules',json={'title':'Ответить на вопросы','role':'marketplace_manager','every':'day'}).json()
    assert client.post('/v2/tasks/schedules',json={'title':'Без числа','role':'buyer','every':'month'}).status_code==422
    assert recurring_v2.tick(app.state.engine)['created']>=2
    queue=client.get('/v2/tasks').json()['items']
    task=next(i for i in queue if i['source']=='recurring' and i['title']=='Сверить остатки на складе')
    assert task['product']['id']==sku_id and task['href']=='/products/'+sku_id and task['source_name']=='Повторяющаяся задача' and not task['automatic']
    # A weekend occurrence starts its work on the first working day that follows.
    from apps.api.services.calendar_presets import working_day
    with Session(app.state.engine) as db:
        from apps.api.domains.business_calendar import calendar_for
        calendar = calendar_for(db, 'demo')
    due = today
    while calendar and not working_day(calendar, due): due += timedelta(days=1)
    due += timedelta(days=1)
    while calendar and not working_day(calendar, due): due += timedelta(days=1)
    actual = dt.fromisoformat(task['due_at']).astimezone(recurring_v2.ZONE)
    assert actual.date() == due
    detail=client.get('/v2/tasks/'+task['id']).json()
    assert detail['history'][0]['how']=='создана по расписанию' and detail['context']['facts'][0]['label']=='Повторяется'
    assert [c['label'] for c in detail['checklist']]==['Сверить остатки','Отправить закупщику'] and not detail['checklist_fixed']
    listing=client.get('/v2/tasks/schedules').json()['items']
    row=next(s for s in listing if s['id']==weekly['id'])
    assert row['open_task']['id']==task['id'] and row['next_on']==(today+timedelta(days=7)).isoformat()
    assert row['steps']==['Сверить остатки','Отправить закупщику']
    # The same day again: nothing new. Tomorrow, while yesterday's task is open: not added on top.
    assert recurring_v2.tick(app.state.engine)['created']==0
    tomorrow=dt.combine(today+timedelta(days=1),dt.min.time()).replace(hour=9,tzinfo=recurring_v2.ZONE)
    result=recurring_v2.tick(app.state.engine,tomorrow);assert result['created']==0 and result['skipped']>=1
    with Session(app.state.engine) as db:
        assert db.get(Schedule,daily['id']).next_on==today+timedelta(days=2)
        assert len(db.scalars(select(Task).where(Task.source=='recurring',Task.object_ref==daily['id'])).all())==1
    # Paused: no next date, no new task.
    d=next(s for s in client.get('/v2/tasks/schedules').json()['items'] if s['id']==daily['id'])
    body={k:d[k] for k in ('title','role','priority','every','weekday','monthday','due_days')}
    r=client.put('/v2/tasks/schedules/'+daily['id'],json={**body,'active':False,'version':d['version']});assert r.status_code==200 and r.json()['next_on'] is None
    assert client.put('/v2/tasks/schedules/'+daily['id'],json={**body,'active':True,'version':d['version']}).status_code==409
    # A buyer sees only buyer schedules and sets tasks only for the buyer role.
    login(client,'buyer')
    assert all(s['role']=='buyer' for s in client.get('/v2/tasks/schedules').json()['items'])
    assert client.post('/v2/tasks/schedules',json={'title':'Чужая роль','role':'logistician','every':'day'}).status_code==403


def test_task_checklist_steps(client):
    login(client);task=client.post('/tasks',json={'title':'Подготовить отгрузку','role':'logistician','due_days':2}).json()
    url=f"/v2/tasks/{task['id']}/checklist"
    detail=client.get('/v2/tasks/'+task['id']).json();assert detail['checklist']==[] and not detail['checklist_fixed']
    r=client.put(url,json={'version':detail['version'],'items':[{'label':'Собрать коробки'},{'label':'Распечатать этикетки'}]});assert r.status_code==200,r.text
    steps=r.json()['checklist'];assert [s['label'] for s in steps]==['Собрать коробки','Распечатать этикетки'] and all(s['key'] for s in steps)
    r=client.put(url,json={'version':r.json()['version'],'items':[{**steps[0],'done':True},steps[1],{'label':'Вызвать машину'}]});assert r.status_code==200,r.text
    data=r.json();assert [s['done'] for s in data['checklist']]==[True,False,False]
    assert client.put(url,json={'version':detail['version'],'items':[]}).status_code==409
    assert client.put(url,json={'version':data['version'],'items':[{'key':'nope','label':'X'}]}).status_code==422
    # A template task: steps are ticked, not rewritten.
    typed=client.post('/task-types/sample_evaluation/create',json={}).json()
    detail=client.get('/v2/tasks/'+typed['id']).json();assert detail['checklist_fixed'] and len(detail['checklist'])==3
    ticked=[{**detail['checklist'][0],'done':True},*detail['checklist'][1:]]
    assert client.put(f"/v2/tasks/{typed['id']}/checklist",json={'version':detail['version'],'items':ticked}).status_code==200
    assert client.put(f"/v2/tasks/{typed['id']}/checklist",json={'version':detail['version']+1,'items':ticked[:2]}).status_code==422
    # Closed: frozen.
    done=client.patch('/tasks/'+task['id'],json={'status':'cancelled','version':data['version']}).json()
    assert client.put(url,json={'version':done['version'],'items':[]}).status_code==422


def test_recurring_task_from_product_card(client):
    with Session(app.state.engine) as db:
        sku_id=db.scalar(select(SKU.id).where(SKU.tenant_id=='demo',SKU.status=='active').order_by(SKU.name.desc()))
    # A product manager sets a repeating task about a product for another role, as for a one-off one.
    login(client,'product_manager')
    r=client.post('/v2/tasks/schedules',json={'title':'Проверить остаток на Ozon','role':'logistician','every':'day','sku_id':sku_id});assert r.status_code==201,r.text
    mine=client.get('/v2/tasks/schedules?sku_id='+sku_id).json()['items']
    assert [s['title'] for s in mine]==['Проверить остаток на Ozon'] and mine[0]['product']['id']==sku_id
    body={k:mine[0][k] for k in ('title','role','priority','every','weekday','monthday','due_days','steps')}
    assert client.put('/v2/tasks/schedules/'+mine[0]['id'],json={**body,'sku_id':sku_id,'active':False,'version':mine[0]['version']}).status_code==200
    # Without a product, only one's own role.
    assert client.post('/v2/tasks/schedules',json={'title':'Без товара','role':'logistician','every':'day'}).status_code==403


def test_task_queue_export(client):
    import csv,io
    login(client);task=client.post('/tasks',json={'title':'=Выгрузить отчёт','role':'logistician','due_days':3}).json()
    r=client.get('/v2/tasks/export?role=logistician&q=выгрузить');assert r.status_code==200,r.text
    assert r.headers['content-type'].startswith('text/csv') and r.content.startswith('\ufeff'.encode())
    rows=list(csv.reader(io.StringIO(r.content.decode('utf-8-sig')),delimiter=';'))
    assert rows[0][:3]==['Задача','Статус','Роль'] and len(rows)==2
    assert rows[1][0]=="'=Выгрузить отчёт" and rows[1][2]=='Логист' and rows[1][-1]=='/tasks/'+task['id']
    assert len(list(csv.reader(io.StringIO(client.get('/v2/tasks/export?role=buyer&q=выгрузить').content.decode('utf-8-sig')),delimiter=';')))==1
    client.patch('/tasks/'+task['id'],json={'status':'cancelled','version':task['version']})
    closed=list(csv.reader(io.StringIO(client.get('/v2/tasks/export?closed=true&q=выгрузить').content.decode('utf-8-sig')),delimiter=';'))
    assert 'Как закрыта' in closed[0] and closed[1][closed[0].index('Как закрыта')]=='вручную'


def test_queue_exposes_checklist_progress_and_next_unfinished_step(client):
    with Session(app.state.engine) as db:
        task = Task(tenant_id='demo', title='Проверить комплект поставки', role='buyer', source='manual',
                    due_at=now()+timedelta(days=1), checklist=[
                        {'key': 'a', 'label': 'Сверить количество', 'done': True},
                        {'key': 'b', 'label': 'Проверить упаковку', 'done': False},
                        {'label': 'Некорректный старый пункт'},
                    ])
        db.add(task);db.commit();task_id=task.id
    login(client, 'buyer')
    row=next(item for item in client.get('/v2/tasks').json()['items'] if item['id']==task_id)
    assert row['progress']=={'total':2,'done':1,'next':'Проверить упаковку'}
    login(client, 'designer')
    assert task_id not in {item['id'] for item in client.get('/v2/tasks').json()['items']}
