"""Team workload from tasks and their transition log."""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from apps.api.main import app
from apps.api.models import Task,now
from apps.api.services.operations import exception_task, resolve_task
from apps.api.services.task_transitions import change_status


def test_workload_counts_open_overdue_and_who_closed(client):
    with Session(app.state.engine) as db:
        for ref in ('a','b','c'):exception_task(db,'demo','v2.s2',ref,'Нет в наличии: '+ref,'logistician')
        db.flush()
        resolve_task(db,'demo','v2.s2','a')
        person=db.scalar(select(Task).where(Task.source=='v2.s2',Task.object_ref=='b'))
        change_status(db,person,person.version,'done',mode='manual',source_kind='workspace.task',actor='user-1')
        late=db.scalar(select(Task).where(Task.source=='v2.s2',Task.object_ref=='c'));late.due_at=now()-timedelta(days=2)
        db.commit()
    login(client);r=client.get('/v2/team/workload');assert r.status_code==200,r.text
    data=r.json()
    role=next(x for x in data['roles'] if x['key']=='logistician')
    source=next(x for x in data['sources'] if x['key']=='v2.s2')
    # The rule closed one task, a person the other; the third is open and late.
    assert role['closed_auto']>=1 and role['closed_by_people']==1 and role['overdue']>=1 and source['name']=='S2 · Нет остатка на маркетплейсе'
    assert source['created']==3 and source['open']==1 and source['closed_auto']==1 and source['closed_by_people']==1 and source['median_hours'] is not None
    assert any(o['title']=='Нет в наличии: c' and o['days']>=1 for o in data['overdue'])
    assert sum(d['created'] for d in data['daily'])>=3 and data['total']['closed_by_people']>=1


def test_roles_matrix_comes_from_the_permission_table(client):
    login(client);r=client.get('/v2/settings/roles');assert r.status_code==200,r.text
    roles={x['role']:x for x in r.json()['roles']}
    assert roles['finance']['areas']['finance']=='write' and roles['buyer']['areas']['finance'] is None
    assert roles['viewer']['areas']['sales']=='read' and roles['designer']['areas']['content']=='write' and roles['head']['approves']
    assert [a['key'] for a in r.json()['areas']][0]=='catalog'
    login(client,'buyer');assert client.get('/v2/settings/roles').status_code==403
