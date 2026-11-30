"""Team workload from tasks and their transition log."""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from apps.api.main import app
from apps.api.models import Task,now
from apps.api.services.operations import exception_task, resolve_task
from apps.api.services.task_transitions import change_status


def test_roles_matrix_comes_from_the_permission_table(client):
    login(client);r=client.get('/v2/settings/roles');assert r.status_code==200,r.text
    roles={x['role']:x for x in r.json()['roles']}
    assert roles['finance']['areas']['finance']=='write' and roles['buyer']['areas']['finance'] is None
    assert roles['viewer']['areas']['sales']=='read' and roles['designer']['areas']['content']=='write' and roles['head']['approves']
    assert [a['key'] for a in r.json()['areas']][0]=='catalog'
    login(client,'buyer');assert client.get('/v2/settings/roles').status_code==403
