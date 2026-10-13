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
        db.commit();sku_id=sku.id
    login(client);r=client.get(f'/v2/products/{sku_id}/tasks');assert r.status_code==200,r.text
    data=r.json()
    assert [t['source'] for t in data['open']]==['v2.s6'] and data['open'][0]['href']=='/sales/reviews'
    assert data['closed_total']>=1 and data['closed'][0]['source']=='v2.s3' and data['closed'][0]['closed_how']=='сама: причины больше нет'
    assert client.get('/v2/products/missing/tasks').status_code==404
