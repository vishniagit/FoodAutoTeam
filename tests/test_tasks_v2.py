"""Task queue by due date, with the product and the screen each task is about."""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from apps.api.main import app
from apps.api.models import SKU,Task,now
from apps.api.services.operations import exception_task, resolve_task


def test_task_page_explains_why_from_the_source(client):
    from apps.api.workspace_models import Review
    with Session(app.state.engine) as db:
        sku=db.scalars(select(SKU).where(SKU.tenant_id=='demo')).all()[0]
        review=Review(tenant_id='demo',source_id='r-why',channel='WB',sku_id=sku.id,text='Пришла мятая коробка',rating=2,status='new',safety_flag=True)
        db.add(review);db.flush()
        task=exception_task(db,'demo','v2.s6',review.id,'Ответить на отзыв 2★','marketplace_manager')
        db.commit();task_id=task.id
    login(client)
    response = client.get(f'/v3/tasks/{task_id}')
    assert response.status_code == 200, response.text
    description = response.json()['description']
    assert 'Пришла мятая коробка' in description
    assert 'Оценка: 2 из 5 ★' in description and 'безопасность' in description
    # Another role's task is not visible at all.
    login(client,'logistician');assert client.get(f'/v3/tasks/{task_id}').status_code==404
