"""A9 formula corpus + snapshot access boundaries. Offline, isolated SQLite only."""
import hashlib
import json
from datetime import timedelta
from pathlib import Path
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_ai_tables import client, login, no_external_calls
from apps.api.main import app
from apps.api.models import Audit
from apps.api.opex_models import OpexEntry, CashPayrollGrant
from apps.api.security import actor
from apps.api.services import ai_table_formula, ai_table_sources
from apps.api.services.marketplace_reports import today

CASES = json.loads(Path('apps/platform/src/sections/tables/formula-cases.json').read_text())


@pytest.mark.parametrize('case', CASES, ids=lambda c: c['expression'])
def test_formula_contract(case):
    value = ai_table_formula.evaluate(case['expression'], case['cells'].get)
    if case['error']: assert value.startswith('#ОШИБКА')
    else: assert value == case['expected']


def copy(client, source='products'):
    return client.post('/v3/tables/system:' + source + '/copy', json={'name': 'Рабочий снимок'})


def test_products_copy_owner_private_financial_and_tenant_boundaries(client):
    login(client, 'head')
    response = copy(client)
    assert response.status_code == 201, response.text
    table = response.json(); identity = table['id']
    assert table['source_kind'] == 'user' and table['acl'] == {'read': [], 'write': []}
    assert table['binding']['source'] == 'system:products'
    rows = client.get(f'/v3/tables/{identity}/rows').json()['items']
    assert rows and rows[0]['cells']['cost'] is not None
    # Even explicitly shared snapshots keep original financial guards.
    shared = client.patch(f'/v3/tables/{identity}', json={'name': table['name'], 'acl': {'read': ['designer'], 'write': []}, 'version': table['version']})
    assert shared.status_code == 200
    login(client, 'designer')
    assert client.get(f'/v3/tables/{identity}/rows').status_code == 403
    assert identity not in {t['id'] for t in client.get('/v3/tables').json()['items']}
    own = copy(client).json()
    assert 'cost' not in {c['key'] for c in own['columns']}
    assert client.post('/v3/tables/system:expenses/copy', json={'name':'Нельзя'}).status_code == 403
    app.dependency_overrides[actor] = lambda: {'id':'foreign','tenant_id':'other','roles':['admin'],'demo':False}
    try: assert client.get(f'/v3/tables/{identity}').status_code == 404
    finally: app.dependency_overrides.pop(actor)
    login(client, 'viewer')
    assert copy(client).status_code == 403
    login(client, 'head')
    with Session(app.state.engine) as db:
        assert db.scalar(select(Audit.id).where(Audit.action == 'table_changed', Audit.detail['kind'].as_string() == 'source_copied'))


def test_empty_source_copied_and_period_is_exactly_90_days(client, monkeypatch):
    login(client, 'head')
    seen = []
    def load(db, user, key, since, until):
        seen.append((key, since, until)); return []
    monkeypatch.setattr(ai_table_sources, 'load', load)
    ai_table_sources.CACHE.clear()
    result = copy(client, 'sales')
    assert result.status_code == 201, result.text
    assert client.get('/v3/tables/' + result.json()['id'] + '/rows').json()['items'] == []
    assert seen == [('sales', today()-timedelta(days=89), today())]
    assert copy(client, 'finance').status_code == 422


def test_payroll_snapshot_grant_revocation_cannot_be_bypassed(client):
    person = {'id':'a9-owner','tenant_id':'demo','roles':['head'],'demo':False}
    app.dependency_overrides[actor] = lambda: person
    try:
        with Session(app.state.engine) as db:
            db.add(OpexEntry(tenant_id='demo', day=today(), amount='100', category='Зарплата', category_code='salary', kind='salary', created_by=person['id']))
            grant = CashPayrollGrant(tenant_id='demo',subject_hash=hashlib.sha256(person['id'].encode()).hexdigest(),source_ref='A9')
            db.add(grant); db.commit(); grant_id = grant.id
        response = copy(client, 'expenses')
        assert response.status_code == 201, response.text
        identity = response.json()['id']
        assert response.json()['binding']['payroll'] is True
        assert len(client.get(f'/v3/tables/{identity}/rows').json()['items']) == 1
        # Rebinding must not strip a snapshot's immutable security provenance.
        assert client.put(f'/v3/tables/{identity}/binding', json={'version':response.json()['version'], 'columns':{}}).status_code == 422
        with Session(app.state.engine) as db:
            db.delete(db.get(CashPayrollGrant,grant_id)); db.commit()
        assert client.get(f'/v3/tables/{identity}/rows').status_code == 403
        assert client.get(f'/v3/tables/{identity}/export.xlsx').status_code == 403
        assert client.get(f'/v3/tables/{identity}/history').status_code == 403
        assert client.post(f'/v3/tables/{identity}/ai-estimate',json={'column':'x','all_empty':True}).status_code == 403
        assert identity not in {t['id'] for t in client.get('/v3/tables').json()['items']}
        plain = copy(client, 'expenses')
        assert plain.status_code == 201 and plain.json()['binding']['payroll'] is False
        assert client.get('/v3/tables/'+plain.json()['id']+'/rows').json()['items'] == []
    finally: app.dependency_overrides.pop(actor)


def test_ai_column_examples_and_auto_accept_config_roundtrip(client):
    login(client, 'head')
    table = client.post('/v3/tables', json={'name':'Шаблон'}).json()
    endpoint = '/v3/tables/' + table['id'] + '/columns'
    config = {'prompt':'Кратко: {name}', 'example':'Длинное → Короткое\nОписание → Суть', 'auto_accept':True, 'template':'summary', 'template_source':'name'}
    result = client.post(endpoint,json={'key':'answer','title':'Кратко','type':'ai','config':config})
    assert result.status_code == 201 and result.json()['config'] == config
    assert client.post(endpoint,json={'key':'bad','title':'Ошибка','type':'ai','config':{**config,'example':{}}}).status_code == 422


def test_source_size_limit_is_atomic(client, monkeypatch):
    from apps.api.services import ai_tables
    login(client, 'head')
    before = len(client.get('/v3/tables').json()['items'])
    monkeypatch.setattr(ai_table_sources, 'load', lambda *args: [{'id':str(i),'code':str(i)} for i in range(ai_tables.CAP+1)])
    ai_table_sources.CACHE.clear()
    result = copy(client)
    assert result.status_code == 422
    assert len(client.get('/v3/tables').json()['items']) == before


def test_snapshot_columns_remain_editable_without_cost_binding_shape(client):
    login(client, 'head')
    table = copy(client).json(); column = next(c for c in table['columns'] if c['key'] == 'name')
    endpoint = f"/v3/tables/{table['id']}/columns/{column['id']}"
    body = {k:v for k,v in column.items() if k != 'id'}
    updated = client.patch(endpoint,json={**body,'title':'Рабочее название'})
    assert updated.status_code == 200, updated.text
    removed = client.request('DELETE',endpoint,json={'version':updated.json()['version']})
    assert removed.status_code == 200, removed.text
    assert client.get('/v3/tables/'+table['id']).json()['binding']['target'] == 'source_snapshot'
