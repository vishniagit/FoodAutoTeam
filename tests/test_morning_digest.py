"""Morning digest per role, built from the morning brief and the role's queue."""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from apps.api.main import app
from apps.api.models import Task,now
from apps.api.services.operations import exception_task


def test_digest_shows_every_role_to_admin_and_own_role_otherwise(client):
    with Session(app.state.engine) as db:
        exception_task(db,'demo','v2.s2','late','Нет в наличии: '+'очень длинное название '*10,'logistician')
        db.flush()
        late=db.scalar(select(Task).where(Task.source=='v2.s2',Task.object_ref=='late'));late.due_at=now()-timedelta(days=2)
        db.commit()
    login(client);r=client.get('/v2/settings/digest');assert r.status_code==200,r.text
    items={x['role']:x for x in r.json()['items']}
    assert len(items)==10 and r.json()['channel'] is None
    logistician=items['logistician']
    assert logistician['tasks']['overdue']>=1 and logistician['text'].startswith('Утренняя сводка · Логист')
    item=next(t for t in logistician['tasks']['items'] if t['title'].startswith('Нет в наличии: очень'))
    assert item['overdue'] and item['title'].endswith('…') and len(item['title'])<=111
    # The head sees the whole queue; a role sees only its own.
    assert items['head']['tasks']['open']>=logistician['tasks']['open']
    login(client,'buyer');mine=client.get('/v2/settings/digest').json()['items']
    assert [x['role'] for x in mine]==['buyer'] and all(a['key'] in ('stockouts','own_stock','growth') for a in mine[0]['attention'])
