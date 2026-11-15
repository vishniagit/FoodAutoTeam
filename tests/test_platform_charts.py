from tests.xlsx_golden import golden
"""P19: isolated SQLite, personal presentation only; no marketplace/network calls."""
import base64
from datetime import datetime
from io import BytesIO
import socket
import pytest
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit
from apps.api.platform_models import PlatformUserPrefs
from test_platform_v3 import client, login_owner, create_user, token, PASSWORD  # noqa: F401


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('P19 must not call external networks')
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(socket.socket, 'connect', forbidden)


def test_auth_and_empty_chart_preferences(client):
    path = '/api/v3/charts/preferences/sales.daily'
    assert client.get(path).status_code == 401
    assert client.put(path, json={}).status_code == 401
    assert client.post('/api/v3/charts/export', json={'title': 'График', 'columns': [{'title': 'Дата'}], 'rows': []}).status_code == 401
    login_owner(client)
    assert client.get(path).json() is None


@pytest.mark.parametrize('role', ['head', 'marketplace_manager', 'designer'])
def test_chart_preferences_personal_merge_reload_audit(client, role):
    login_owner(client)
    invitation = create_user(client, 'charts-user', [role]).json()
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(invitation), 'password': PASSWORD}).status_code == 200
    me = client.get('/api/v3/me').json()
    client.put('/api/v3/me/prefs', json={**me['prefs'], 'theme': 'dark'})
    settings = {'view': 'stacked', 'grain': 'week', 'hidden': ['ozon'], 'zero': False, 'period': '2026-10-01:2026-10-31'}
    path = '/api/v3/charts/preferences/sales.daily'
    saved = client.put(path, json=settings)
    assert saved.status_code == 200, saved.text
    assert client.put('/api/v3/charts/preferences/finance.pnl', json={'view': 'table'}).status_code == 200
    assert client.get(path).json() == saved.json()
    prefs = client.get('/api/v3/me').json()['prefs']
    assert prefs['theme'] == 'dark' and len(prefs['charts']) == 2
    with Session(client.app.state.engine) as db:
        events = list(db.scalars(select(Audit).where(Audit.action == 'platform.chart.preferences.updated')))
        assert len(events) == 2 and events[0].detail['chart_id'] == 'sales.daily'
    # Neither another account nor another tenant receives these settings.
    login_owner(client, login='another-owner')
    assert client.get(path).json() is None
    login_owner(client, tenant='other', login='other-owner')
    assert client.get(path).json() is None


@pytest.mark.parametrize('patch', [{'view': 'pie'}, {'grain': 'year'}, {'top': 8}, {'period': '2026-02-30:2026-03-10'}, {'period': '2026-10-31:2026-10-01'}, {'period': '2026-13'}, {'hidden': ['x' * 161]}, {'subject': 'other'}, {'mode': 'made-up'}])
def test_chart_preference_validation(client, patch):
    login_owner(client)
    assert client.put('/api/v3/charts/preferences/sales.daily', json=patch).status_code == 422


def test_corrupt_stored_settings_do_not_break_screen(client):
    login_owner(client)
    me = client.get('/api/v3/me').json()
    with Session(client.app.state.engine) as db:
        db.add(PlatformUserPrefs(tenant_id='demo', subject=me['id'], prefs={'charts': {'sales.daily': {'view': 'future-view'}}}))
        db.commit()
    assert client.get('/api/v3/charts/preferences/sales.daily').json() is None


def test_xlsx_matches_displayed_values_types_conditions_and_formula_safety(client):
    login_owner(client)
    body = {'title': 'Выручка', 'columns': [{'title': 'Дата', 'kind': 'date'}, {'title': 'WB · ₽', 'kind': 'money'}, {'title': 'Ozon · %', 'kind': 'percent'}, {'title': '=Формула', 'kind': 'text'}],
            'rows': [['2026-10-01', 1234.56, 12.5, '=HYPERLINK("bad")'], ['2026-10-02', None, 0, '+cmd']],
            'conditions': {'Период': 'Октябрь 2026', 'Скрыты': 'Яндекс Маркет'}}
    response = client.post('/api/v3/charts/export', json=body)
    assert response.status_code == 200, response.text
    workbook = golden(response, client.app.state.engine, 'platform.chart.exported')
    data = workbook['Данные графика']
    assert data['A2'].value == datetime(2026, 10, 1) and data['A2'].number_format == 'dd.mm.yyyy'
    assert data['B2'].value == 1234.56 and data['B2'].data_type == 'n' and '₽' in data['B2'].number_format
    assert data['C2'].value == 12.5 and data['C3'].value == 0
    assert data['B3'].value == 'нет данных'
    assert data['D1'].data_type == data['D2'].data_type == data['D3'].data_type == 's'
    conditions = dict(workbook['Условия выгрузки'].values)
    assert conditions['На экране · Период'] == 'Октябрь 2026' and conditions['Автор'] == 'Имя автора не указано'


def test_empty_and_malformed_export(client):
    login_owner(client)
    body = {'title': 'График', 'columns': [{'title': 'Количество', 'kind': 'number'}], 'rows': []}
    response = client.post('/api/v3/charts/export', json=body)
    assert response.status_code == 200
    workbook = golden(response, client.app.state.engine, 'platform.chart.exported')
    assert workbook.active.max_row == 1
    for rows in ([['bad']], [[1, 2]], [['x' * 501]]):
        assert client.post('/api/v3/charts/export', json={**body, 'rows': rows}).status_code == 422


def test_chart_export_labels_client_snapshot_even_if_conditions_claim_server_data(client):
    login_owner(client)
    response = client.post('/api/v3/charts/export', json={
        'title': 'Выручка', 'columns': [{'title': 'Сумма', 'kind': 'money'}], 'rows': [[1367416.32]],
        'conditions': {'Основание': 'Серверные данные', 'Период графика': '2026-10'}})
    book = golden(response, client.app.state.engine, 'platform.chart.exported')
    assert dict(book['Условия выгрузки'].values)['Основание'].startswith('Снимок экрана:')
    assert 'снимок-экрана-2026-10.xlsx' in response.json()['filename']
