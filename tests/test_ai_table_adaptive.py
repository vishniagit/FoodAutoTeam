"""P26: persisted adaptive views and full-filter, reader-safe server aggregates."""
import json
from pathlib import Path
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, func, text
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit, SKU
from apps.api.security import actor
from test_api import client, login
from test_ai_tables import table, column, add, ROOT, no_external_calls


def test_adaptive_view_roundtrip_cas_audit_and_validation(client):
    identity = table(client)['id']
    column(client, identity, 'n', 'number')
    column(client, identity, 'name')
    layout = {'column_order': ['name', 'n'], 'wrap_columns': ['name'], 'row_density': 'high',
              'freeze_columns': 2, 'summary': 'avg', 'zoom': 125, 'width_mode': 'fit',
              'narrow_kind': 'list', 'collapsed_groups': ['null'], 'photo_column': 'name'}
    body = {'name': 'Адаптивный вид', 'column_widths': {'n': 132}, 'hidden_columns': ['name'], 'layout': layout}
    response = client.post(f'{ROOT}/{identity}/views', json=body)
    assert response.status_code == 201, response.text
    view = response.json()
    assert view['layout'] == layout
    assert client.get(f'{ROOT}/{identity}').json()['views'][0]['layout'] == layout
    updated = client.patch(f'{ROOT}/{identity}/views/{view["id"]}', json={**body, 'layout': {**layout, 'zoom': 80}, 'version': 1})
    assert updated.status_code == 200 and updated.json()['version'] == 2
    assert client.patch(f'{ROOT}/{identity}/views/{view["id"]}', json={**body, 'version': 1}).status_code == 409
    for bad in [{'zoom': 126}, {'zoom': 79}, {'freeze_columns': -1}, {'column_order': ['absent']},
                {'column_order': ['n', 'n']}, {'wrap_columns': ['absent']}, {'photo_column': 'absent'},
                {'row_density': 'broken'}, {'summary': 'eval'}, {'narrow_kind': 'broken'}]:
        assert client.post(f'{ROOT}/{identity}/views', json={**body, 'layout': bad}).status_code == 422
    login(client, 'viewer')
    assert client.get(f'{ROOT}/{identity}/views').status_code == 200
    assert client.post(f'{ROOT}/{identity}/views', json=body).status_code == 403
    with Session(app.state.engine) as db:
        actions = [v.detail['kind'] for v in db.scalars(select(Audit).where(Audit.action == 'table_changed'))]
        assert 'view_created' in actions and 'view_updated' in actions


def test_empty_and_full_filtered_summary_not_the_loaded_page(client):
    assert client.get(f'{ROOT}/missing/summary').status_code == 401
    identity = table(client)['id']
    column(client, identity, 'n', 'number')
    column(client, identity, 'cash', 'money')
    column(client, identity, 'group')
    empty = client.get(f'{ROOT}/{identity}/summary').json()
    assert empty['count'] == 0 and empty['columns']['cash'] == {'count': 0, 'sum': None, 'avg': None}
    add(client, identity, [{'n': str(i), 'cash': i, 'group': 'А' if i % 2 else 'Б'} for i in range(500)])
    add(client, identity, [{'n': '500', 'cash': -1, 'group': 'А'}, {'group': None}])
    fs = [{'key': 'n', 'op': 'gte', 'value': '490'}]
    result = client.get(f'{ROOT}/{identity}/summary', params={'filters': json.dumps(fs), 'group_by': 'group'})
    assert result.status_code == 200, result.text
    data = result.json()
    assert data['count'] == 11
    assert data['columns']['n'] == {'count': 11, 'sum': '5445', 'avg': '495'}
    assert data['columns']['cash']['sum'] == '4944'
    assert sum(g['count'] for g in data['groups']) == 11
    all_rows = client.get(f'{ROOT}/{identity}/summary', params={'group_by': 'group'}).json()
    assert all_rows['count'] == 502
    assert all_rows['columns']['n']['count'] == 501
    assert all_rows['columns']['cash']['sum'] == '124749'
    null = next(g for g in all_rows['groups'] if g['key'] == 'null')
    assert null['value'] is None and null['columns']['n']['sum'] is None
    assert client.get(f'{ROOT}/{identity}/summary', params={'group_by': 'absent'}).status_code == 422
    assert client.get(f'{ROOT}/{identity}/summary', params={'filters': 'bad'}).status_code == 422
    assert client.get(f'{ROOT}/{identity}/summary', params={'filters': json.dumps([{'key': 'missing'}])}).status_code == 422
    assert client.get(f'{ROOT}/{identity}/summary', params={'filters': json.dumps(fs * 21)}).status_code == 422


def test_summary_preserves_lookup_formula_rights_and_tenant_boundary(client):
    identity = table(client)['id']
    column(client, identity, 'sku', 'link', {'target': 'product'})
    column(client, identity, 'cost', 'lookup', {'link_column': 'sku', 'field': 'cost'})
    column(client, identity, 'double', 'formula', {'expression': '{cost}*2'})
    with Session(app.state.engine) as db: sku = db.scalar(select(SKU.id).where(SKU.code == 'ST-001'))
    add(client, identity, [{'sku': sku}])
    head = client.get(f'{ROOT}/{identity}/summary').json()
    assert head['columns']['cost']['sum'] == '21500'
    assert head['columns']['double']['sum'] == '43000'
    login(client, 'designer')
    data = client.get(f'{ROOT}/{identity}/summary', params={'group_by': 'cost'}).json()
    assert data['columns']['cost'] == {'count': 0, 'sum': None, 'avg': None}
    assert data['columns']['double']['sum'] is None
    assert data['groups'][0]['value'] is None
    assert client.get(f'{ROOT}/system:products/summary').status_code == 200
    assert client.get(f'{ROOT}/system:finance/summary').status_code == 403
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['admin']}
    assert client.get(f'{ROOT}/{identity}/summary').status_code == 404
    app.dependency_overrides.pop(actor)


def test_view_migration_upgrade_downgrade_roundtrip(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'migration.db'))
    config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 'f1a2b3c4d5e6')
        connection.execute(text("INSERT INTO ai_tables(id,tenant_id,created_at,updated_at,name,description,owner,acl,source_kind,version) VALUES ('t','t',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'T','','u','{}','user',1)"))
        connection.execute(text("INSERT INTO ai_table_views(id,tenant_id,created_at,updated_at,table_id,name,kind,filters,sorts,hidden_columns,column_widths,version) VALUES ('v','t',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'t','V','grid','[]','[]','[]','{}',1)"))
        command.upgrade(config, 'head')
        assert connection.scalar(text("SELECT layout FROM ai_table_views WHERE id='v'")) == '{}'
        command.check(config)
        command.downgrade(config, 'f1a2b3c4d5e6')
        assert 'layout' not in {v['name'] for v in inspect(connection).get_columns('ai_table_views')}
        assert connection.scalar(text("SELECT name FROM ai_table_views WHERE id='v'")) == 'V'
        command.upgrade(config, 'head')
    engine.dispose()


def test_private_summary_denied_and_read_does_not_append_audit(client):
    identity = table(client, acl={'read': [], 'write': []})['id']
    column(client, identity, 'n', 'number')
    with Session(app.state.engine) as db:
        before = db.scalar(select(func.count()).select_from(Audit))
    assert client.get(f'{ROOT}/{identity}/summary').status_code == 200
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Audit)) == before
    login(client, 'marketplace_manager')
    assert client.get(f'{ROOT}/{identity}/summary').status_code == 403
