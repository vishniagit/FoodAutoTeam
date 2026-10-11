from datetime import timedelta

import pytest
from sqlalchemy import delete, event
from sqlalchemy.orm import Session

from apps.api import security
from apps.api.domains import paged_lists
from apps.api.models import Audit, Notification, SKU, Task
from apps.api.workspace_models import Employee
from apps.api.services.pagination import Cursor, decode, encode
from test_role_dashboard import AT, dashboard


@pytest.fixture
def pages(dashboard, monkeypatch):
    client, engine, user = dashboard
    client.app.include_router(paged_lists.router)
    monkeypatch.setattr(paged_lists, 'now', lambda: AT)
    with Session(engine) as db:
        db.execute(delete(Task))
        for tenant in ['one', 'two']:
            for role in ['buyer', 'head', 'admin', 'designer']:
                for i in range(5):
                    identity = f'{tenant}-{role}-{i}'
                    db.add(Task(id=identity, tenant_id=tenant, role=role, title=identity, source='manual',
                        status='open' if i%2 else 'waiting', created_at=AT-timedelta(minutes=1), due_at=AT))
                    db.add(Notification(id=identity, tenant_id=tenant, role=role, title=identity, kind='fixture', object_ref=identity,
                        created_at=AT-timedelta(minutes=1), read_at=AT if i==0 else None, resolved_at=AT if i==1 else None))
                    db.add(Audit(id=identity, tenant_id=tenant, actor='synthetic', action='test.even' if i%2==0 else 'test.odd', detail={}, created_at=AT-timedelta(minutes=1)))
        db.commit()
    return client, engine, user


def collect(client, path):
    items = []; cursor = None
    while True:
        response = client.get(path+('&cursor='+cursor if cursor else ''))
        assert response.status_code == 200, response.text
        data = response.json(); items.extend(data['items'])
        assert response.headers['cache-control'] == 'no-store'
        assert data['has_more'] is bool(data['next_cursor'])
        if not data['has_more']:
            return items
        cursor = data['next_cursor']


@pytest.mark.parametrize('role', security.ROLES)
def test_task_pages_preserve_role_scope_and_tenant(pages, role):
    client, _, user = pages
    user['roles'] = [role]
    items = collect(client, '/tasks-page?limit=2')
    expected = {t['id'] for t in client.get('/tasks').json()}
    assert {item['id'] for item in items} == expected
    assert len(items) == len(expected)
    assert all(item['id'].startswith('one-') for item in items)


def test_duplicate_timestamp_keyset_filters_and_later_insert(pages):
    client, engine, _ = pages
    first = client.get('/tasks-page?limit=2&status=waiting').json()
    assert [row['id'] for row in first['items']] == ['one-buyer-4','one-buyer-2']
    with Session(engine) as db:
        db.add(Task(id='new',tenant_id='one',role='buyer',title='later',status='waiting',created_at=AT+timedelta(seconds=1),due_at=AT))
        db.commit()
    second = client.get('/tasks-page',params={'limit':2,'status':'waiting','cursor':first['next_cursor']}).json()
    assert [row['id'] for row in second['items']] == ['one-buyer-0']
    assert second['as_of'] == first['as_of'] and not second['has_more'] and second['next_cursor'] is None
    assert client.get('/tasks-page',params={'limit':2,'status':'open','cursor':first['next_cursor']}).status_code == 422


def test_scope_permissions_actor_endpoint_and_tenant_changes_reject_bookmarks(pages, monkeypatch):
    client, _, user = pages
    cursor = client.get('/tasks-page?limit=1').json()['next_cursor']
    assert client.get('/catalog-page',params={'cursor':cursor}).status_code == 422
    user['id'] = 'other-actor'
    assert client.get('/tasks-page',params={'cursor':cursor}).status_code == 422
    user['id'] = 'test'; user['tenant_id'] = 'two'
    assert client.get('/tasks-page',params={'cursor':cursor}).status_code == 422
    user['tenant_id'] = 'one'
    monkeypatch.setitem(security.PERMISSIONS,'buyer',security.PERMISSIONS['buyer']|{'audit.read'})
    assert client.get('/tasks-page',params={'cursor':cursor}).status_code == 422


@pytest.mark.parametrize('role,expected', [('head',5),('admin',20),('buyer',5)])
def test_notifications_reuse_admin_only_all_roles_rule(pages, role, expected):
    client, _, user = pages
    user['roles'] = [role]
    rows = collect(client,'/notifications-page?limit=2')
    assert len(rows) == expected
    assert all(row['id'].startswith('one-') for row in rows)
    if role != 'admin':
        assert {row['role'] for row in rows} == {role}
    filtered = collect(client,'/notifications-page?limit=2&unread=true&resolved=false')
    assert len(filtered) == (12 if role=='admin' else 3)
    assert all(row['read_at'] is None and row['resolved_at'] is None for row in filtered)


def test_catalog_financial_redaction_and_audit_permissions_filters(pages):
    client, _, user = pages
    catalog = client.get('/catalog-page?category=manual&status=draft').json()
    assert len(catalog['items']) == 1 and 'cost' not in catalog['items'][0]
    assert client.get('/audit-page').status_code == 403
    user['roles'] = ['head']
    assert client.get('/catalog-page').json()['items'][0]['cost'] == '1.00'
    audit = collect(client,'/audit-page?limit=3&action=test.even')
    assert len(audit) == 12 and all(item['action']=='test.even' for item in audit)
    assert all(item['id'].startswith('one-') for item in audit)


@pytest.mark.parametrize('query', ['limit=0','limit=101','limit=bad','cursor=bad','cursor='+'x'*2049,'status=oops','role=unknown','source=bad%25source'])
def test_invalid_query_inputs(pages, query):
    client, _, _ = pages
    assert client.get('/tasks-page?'+query).status_code == 422


def test_empty_page_and_read_only_single_bounded_query(pages):
    client, engine, user = pages
    user['tenant_id'] = 'empty'
    statements = []

    def capture(_, __, statement, ___, ____, _____):
        if statement.lstrip().upper().startswith('SELECT'):
            statements.append(statement)

    event.listen(engine,'before_cursor_execute',capture)
    try:
        data = client.get('/tasks-page?limit=2').json()
    finally:
        event.remove(engine,'before_cursor_execute',capture)
    assert data['items'] == [] and data['next_cursor'] is None and data['has_more'] is False
    assert len(statements) == 1 and 'LIMIT' in statements[0]


def test_escaped_search_is_literal_trimmed_and_bound_to_bookmark(pages):
    client, engine, _ = pages
    with Session(engine) as db:
        for i in range(3):
            db.get(Task,f'one-buyer-{i}').title = 'Literal 50%_/'
        db.get(SKU,'one').name = 'Literal 50%_/'
        db.commit()
    result = client.get('/tasks-page',params={'limit':1,'q':' 50%_/ '}).json()
    assert len(result['items']) == 1 and result['has_more']
    cursor = result['next_cursor']
    assert client.get('/tasks-page',params={'cursor':cursor,'q':'50%_/'}).status_code == 200
    assert client.get('/tasks-page',params={'cursor':cursor,'q':'50'}).status_code == 422
    assert len(collect(client,'/tasks-page?limit=2&q=50%25_%2F')) == 3
    assert len(client.get('/catalog-page',params={'q':'50%_/'}).json()['items']) == 1
    assert client.get('/tasks-page',params={'q':' '*5}).status_code == 422
    assert client.get('/catalog-page',params={'q':'x'*121}).status_code == 422
    assert client.get('/catalog-page',params={'q':"' OR 1=1 --"}).json()['items'] == []


def test_prefetched_assignees_use_two_queries_and_preserve_can_work_policy(pages):
    client, engine, user = pages
    with Session(engine) as db:
        for identity, tenant, subject, active in [('mine','one','test',True),('other','one','another',True),('inactive','one','inactive-subject',False),('foreign','two','test',True)]:
            db.add(Employee(id=identity,tenant_id=tenant,subject=subject,name=identity.upper(),active=active,roles=['buyer']))
        for i, identity in enumerate(['mine','other','inactive','foreign',None]):
            db.get(Task,f'one-buyer-{i}').assignee_id = identity
        db.commit()
    statements = []

    def capture(_, __, statement, ___, ____, _____):
        if statement.lstrip().upper().startswith('SELECT'):
            statements.append(statement)

    event.listen(engine,'before_cursor_execute',capture)
    try:
        rows = client.get('/tasks-page?limit=100').json()['items']
    finally:
        event.remove(engine,'before_cursor_execute',capture)
    assert len(statements) == 2
    assert 'employees.tenant_id' in statements[1]
    by_id = {row['id']:row for row in rows}
    assert by_id['one-buyer-0']['can_update'] is True
    assert by_id['one-buyer-1']['can_update'] is False
    assert by_id['one-buyer-2']['can_update'] is False
    assert by_id['one-buyer-3']['can_update'] is False
    assert by_id['one-buyer-3']['assignee_name'] is None
    assert by_id['one-buyer-4']['can_update'] is True
    assert all({'checklist','sla_snapshot','object_ref','type_code'} <= set(row) for row in rows)
    user['id'] = 'inactive-subject'
    inactive = next(row for row in client.get('/tasks-page?limit=100').json()['items'] if row['id']=='one-buyer-2')
    assert inactive['can_update'] is False
    user['roles'] = ['head']
    assert all(row['can_update'] for row in client.get('/tasks-page?limit=100').json()['items'])


def test_unsigned_bookmark_modification_never_replaces_tenant_or_role_sql(pages):
    client, _, _ = pages
    first = client.get('/tasks-page?limit=1').json()
    import base64
    import json
    raw = json.loads(base64.urlsafe_b64decode(first['next_cursor']+'='*(-len(first['next_cursor'])%4)))
    cursor = decode(first['next_cursor'], raw['fingerprint'])
    changed = encode(Cursor(cursor.created_at,'two-designer-z',cursor.as_of,cursor.fingerprint))
    data = client.get('/tasks-page',params={'cursor':changed,'limit':100}).json()
    assert data['cursor_signed'] is False
    assert len(data['items']) == 5
    assert all(row['role']=='buyer' and row['id'].startswith('one-') for row in data['items'])


def test_catalog_brand_search_is_literal_tenant_scoped_and_cost_not_selected(pages):
    client,engine,user=pages
    with Session(engine) as db:
        for tenant in ['one','two']:
            db.add(SKU(id='brand-'+tenant,tenant_id=tenant,code='BR-'+tenant,name='Brand product',category='manual',brand='Brand 50%_/',price=5,cost=2,stock=0,channels=[],status='draft',created_at=AT-timedelta(minutes=1)))
        db.add(SKU(id='other-brand',tenant_id='one',code='OTHER',name='Other product',category='manual',brand='Brand 500X/',price=5,cost=2,stock=0,channels=[],status='draft',created_at=AT-timedelta(minutes=1)))
        db.commit()
    statements=[]
    def capture(conn,cursor,statement,parameters,context,executemany):
        if statement.lstrip().startswith('SELECT'):statements.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:
        response=client.get('/catalog-page',params={'limit':25,'q':'50%_/'})
    finally:event.remove(engine,'before_cursor_execute',capture)
    assert response.status_code==200
    assert [row['id'] for row in response.json()['items']]==['brand-one']
    assert 'cost' not in response.json()['items'][0]
    assert any('FROM skus' in statement for statement in statements)
    assert all('skus.cost' not in statement for statement in statements)
    user['roles']=['head']
    assert client.get('/catalog-page',params={'q':'50%_/'}).json()['items'][0]['cost']=='2.00'


def test_catalog_search_ignores_cyrillic_case_without_changing_saved_text(pages):
    client,engine,_=pages
    with Session(engine) as db:
        db.add(SKU(id='unicode-search',tenant_id='one',code='UNICODE',name='Гранола с Миндалём',category='manual',brand='Орехи',price=5,cost=2,stock=0,channels=[],status='draft',created_at=AT-timedelta(minutes=1)))
        db.commit()
    for query in ['гранола','МИНДАЛЁМ','ОРЕХИ','unicode']:
        response=client.get('/catalog-page',params={'q':query})
        assert response.status_code==200
        assert [item['id'] for item in response.json()['items']]==['unicode-search']
    with Session(engine) as db:assert db.get(SKU,'unicode-search').name=='Гранола с Миндалём'
