"""Flexible company parameters, display preferences and catalog dictionaries."""
import base64
import json
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

from alembic import command
from alembic.config import Config
from openpyxl import load_workbook
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from apps.api.models import Audit, SKU, Task
from apps.api.platform_models import PlatformDataVersion, PlatformUserPrefs
from apps.api.services import calc_settings as calc, funnel_v2, sku_lifecycle, trends_v2
from apps.api.services import platform_snapshots, wb_stock_v2, workload_v2
from test_calc_settings_ms6 import ROOT, access, engine, identity, populated, view  # noqa: F401

from test_platform_api_core import offline  # noqa: F401

MATRIX = '/v3/products/matrix'
CATALOG = '/v3/products/catalog'
KEY = 'catalog.matrix_workbook'


def save(client, version, changes, scoped=()):
    response = client.put(ROOT, json={'version': version, 'changes': changes, 'scoped': list(scoped)})
    assert response.status_code == 200, response.text
    return response.json()


def test_scope_inheritance_backup_preview_and_selected_apply(access, engine):
    client, user = access
    user.update(identity('marketplace_manager'))
    original, parameters = view(client.get(ROOT))
    assert original['version'] == 0
    assert parameters['products.lost_days']['scopes'] == ['marketplace']
    assert parameters['products.lost_days']['marketplaces']['wb']['value'] == 28
    company_backup = client.get(ROOT + '/export').json()
    assert len(company_backup['entries']) == len(calc.PARAMETERS)
    assert client.post(ROOT + '/import/preview', json=company_backup).status_code == 403

    user.update(identity())
    with Session(engine) as db:
        before = platform_snapshots.watermark(db, user['tenant_id'], 'sales_prices')
    first = save(client, 0, {'products.lost_days': 21, 'ads.target_cpo': '150'}, (
        {'key': 'products.lost_days', 'scope': 'wb', 'value': 7},
        {'key': 'ads.target_cpo', 'scope': 'ozon', 'value': None},
    ))
    assert first['version'] == 1
    with Session(engine) as db:
        tenant = user['tenant_id']
        assert [calc.get(db, tenant, 'products.lost_days', p) for p in ('wb', 'ozon', 'ym', None)] == [7, 21, 21, 21]
        assert calc.get(db, tenant, 'ads.target_cpo', 'ozon') is None
        assert calc.get(db, tenant, 'ads.target_cpo', 'wb') == Decimal(150)
        assert db.get(PlatformDataVersion, (tenant, 'sales')).version == 4
        assert platform_snapshots.watermark(db, tenant, 'sales_prices') != before
        audits = list(db.scalars(select(Audit).where(Audit.action == calc.ACTION)))
        assert len(audits) == 4
        assert any(log.detail['scope'] == 'wb' and log.detail['before'] == 28 for log in audits)
    for invalid in (
        {'scope': 'ozon', 'key': 'unit.facts_days', 'value': 1},
        {'scope': 'wb', 'key': 'products.lost_days', 'value': 0},
        {'scope': 'fake', 'key': 'products.lost_days', 'value': 7},
        {'scope': 'wb', 'key': 'products.lost_days', 'reset': True, 'value': 7},
    ):
        assert client.put(ROOT, json={'version': 1, 'scoped': [invalid]}).status_code == 422
    assert client.put(ROOT, json={'version': 1, 'scoped': [
        {'scope': 'wb', 'key': 'ads.position_min', 'value': 9},
    ]}).status_code == 422

    backup = client.get(ROOT + '/export').json()
    assert client.post(ROOT + '/import/preview', json=backup).json()['differences'] == []
    bad = {'format': backup['format'], 'entries': [{'scope': '', 'key': 'other.unknown', 'value': 1}]}
    assert client.post(ROOT + '/import/preview', json=bad).status_code == 422
    assert client.post(ROOT + '/import/preview', json={**backup, 'tenant_id': 'foreign'}).status_code == 422
    changes = client.post(ROOT + '/import/preview', json=company_backup).json()
    assert len(changes['differences']) == 4
    wb = next(entry for entry in changes['differences'] if entry['scope'] == 'wb')
    assert wb['reset'] and (wb['before'], wb['after']) == (7, 28)
    final = save(client, changes['version'], {}, ({'scope': 'wb', 'key': wb['key'], 'reset': True},))
    assert final['version'] == 2
    assert final['history'][0]['after'] == 21 and not final['history'][0]['after_override']
    user.update(identity(tenant='someone-else'))
    assert view(client.get(ROOT))[1]['products.lost_days']['marketplaces']['wb']['value'] == 28


def test_effective_display_is_private_and_preserves_other_preferences(access, engine):
    client, user = access
    path = ROOT + '/display'
    display = 'display.period'
    save(client, 0, {display: '14 дней', 'display.provider': 'Ozon'})
    user.update(identity('marketplace_manager'))
    params = {row['key']: row for row in client.get(path).json()['parameters']}
    assert params[display]['personal'] is None and params[display]['value'] == '14 дней'
    with Session(engine) as db:
        db.add(PlatformUserPrefs(tenant_id=user['tenant_id'], subject=user['id'], prefs={'charts': {'test': {}}}))
        db.commit()
    payload = {'changes': {display: '7 дней'}}
    saved = client.put(path, json=payload)
    assert saved.status_code == 200
    assert {p['key']: p for p in saved.json()['parameters']}[display]['value'] == '7 дней'
    assert client.get('/v3/me').json()['display_settings'][display] == '7 дней'
    assert client.put(path, json={'changes': {'catalog.idle_days': '7'}}).status_code == 422
    assert client.put(path, json={'changes': {display: '133 дня'}}).status_code == 422
    with Session(engine) as db:
        member = db.get(PlatformUserPrefs, (user['tenant_id'], user['id']))
        assert member.prefs['charts'] == {'test': {}}
        assert db.scalar(select(Audit).where(Audit.action == 'platform.prefs.display_updated')).actor == user['id']
    original = client.put(path, json={'changes': {display: None}}).json()
    assert {p['key']: p for p in original['parameters']}[display]['value'] == '14 дней'


def preview(client, raw):
    response = client.post(MATRIX + '/preview', json={'xlsx_base64': base64.b64encode(raw).decode()})
    assert response.status_code == 200, response.text
    return response.json()


def test_workbook_dictionary_preview_and_roundtrip(access, engine):
    client, user = access
    config = {
        'sheets': {'main': 'Товары', 'recipes': 'Состав'},
        'headers': {'main': {'code': {'export': 'Наш артикул', 'aliases': ['Старый артикул']}}},
        'statuses': {'main': {'paused': {'export': 'Остановлен', 'aliases': ['На паузе']}},
                     'recipes': {'active': {'export': 'В работе'}}},
        'selected_groups': ['status_differs'],
    }
    save(client, 0, {KEY: json.dumps(config, ensure_ascii=False)})
    with Session(engine) as db:
        db.add(SKU(id='basic', tenant_id=user['tenant_id'], code='NEW-1', name='Товар для матрицы',
                   category='', stock=0, price=0, cost=0, status='active'))
        db.commit()
    archive = client.get(MATRIX + '/export').content
    assert preview(client, archive)['items'][0]['kind'] == 'ok'
    output = load_workbook(BytesIO(archive))
    assert output.sheetnames[:2] == ['Товары', 'Состав']
    cell = next(cell for cell in output['Товары'][1] if cell.value == 'Наш артикул')
    cell.value = 'Старый артикул'
    status = next(cell.column for cell in output['Товары'][1] if cell.value == 'Статус')
    output['Товары'].cell(2, status).value = 'На паузе'
    modified = BytesIO()
    output.save(modified)
    result = preview(client, modified.getvalue())
    assert result['header_matches'] == [
        {'sheet': 'main', 'field': 'code', 'header': 'Старый артикул', 'canonical': 'Новое SKU Slim Team'}]
    selected = next(item for item in result['items'] if item['kind'] == 'status_differs')
    assert selected['default_selected'] and selected['status_change']['target_status'] == 'paused'
    invalid = {'statuses': {'main': {'active': {'aliases': ['Дубль']}, 'paused': {'aliases': [' дУбль ']}}}}
    assert client.put(ROOT, json={'version': 1, 'changes': {KEY: json.dumps(invalid)}}).status_code == 422
    invalid = {'headers': {'main': {'name': {'aliases': ['Новое SKU Slim Team']}}}}
    assert client.put(ROOT, json={'version': 1, 'changes': {KEY: json.dumps(invalid)}}).status_code == 422
    save(client, 1, {KEY: '{}'})
    assert client.post(MATRIX + '/apply', json={'sha256': result['sha256'], 'selections': [selected['id']],
        'idempotency_key': 'st-dictionary-1'}).status_code == 409


def test_custom_reason_and_historical_labels(access, engine):
    client, user = access
    key = 'catalog.lifecycle_reasons'
    reason = {'label': 'До новой поставки', 'action': 'paused', 'resume_days': 12}
    with Session(engine) as db:
        db.add(SKU(id='idle', tenant_id=user['tenant_id'], code='IDLE', name='Нет продаж', category='',
                   status='active', stock=0, price=0, cost=0))
        db.commit()
    save(client, 0, {key: json.dumps({'reorder': reason, 'season': {'hidden': True}}, ensure_ascii=False)})
    rows = client.get(CATALOG + '/status-reasons').json()['reasons']
    assert not any(row['id'] == 'season' for row in rows)
    assert next(row for row in rows if row['id'] == 'reorder')['resume_days'] == 12
    hidden = client.get(CATALOG + '/status-reasons', params={'include_hidden': True}).json()['reasons']
    assert next(row for row in hidden if row['id'] == 'season')['system']
    assert client.post(CATALOG + '/status', json={'ids': ['idle'], 'status': 'paused', 'reason': 'reorder'}).status_code == 200
    save(client, 1, {key: json.dumps({'reorder': dict(reason, label='Другая подпись', hidden=True)}, ensure_ascii=False)})
    history = client.get(CATALOG + '/items/idle/status-history').json()
    assert history['current']['reason_label'] == reason['label']
    assert history['items'][0]['reason_label'] == reason['label']
    user.update(identity('marketplace_manager'))
    assert client.get(CATALOG + '/status-reasons', params={'include_hidden': True}).status_code == 403


def test_st_migration_preserves_company_and_removes_market_scope_on_downgrade(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "st.sqlite"}')
    config = Config('alembic.ini')
    with engine.connect() as db:
        config.attributes['connection'] = db
        command.upgrade(config, 'mx1a1b2c3d4e')
        db.execute(text(
            "INSERT INTO platform_calc_settings (tenant_id,key,value,version,changed_by,changed_at) "
            "VALUES ('st','products.lost_days','21',1,'fixture','2026-11-26 12:00:00')"))
        db.commit()
        command.upgrade(config, 'head')
        assert db.execute(text("SELECT scope, value FROM platform_calc_settings")).one() == ('', 21)
        db.execute(text(
            "INSERT INTO platform_calc_settings (tenant_id,key,scope,value,version,changed_by,changed_at) "
            "VALUES ('st','products.lost_days','wb','7',2,'fixture','2026-11-26 12:00:00')"))
        db.commit()
        command.check(config)
        command.downgrade(config, 'mx1a1b2c3d4e')
        assert {c['name'] for c in inspect(db).get_columns('platform_calc_settings')} == {
            'tenant_id', 'key', 'value', 'version', 'changed_by', 'changed_at'}
        assert db.execute(text('SELECT value FROM platform_calc_settings')).scalar_one() == 21
        db.commit()
    engine.dispose()
