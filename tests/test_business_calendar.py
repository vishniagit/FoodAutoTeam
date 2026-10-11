from datetime import datetime, timezone
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.calendar_models import BusinessCalendar
from apps.api.domains.business_calendar import CalendarSettings, calculate_deadline
from apps.api.models import Audit
from apps.api.security import actor, ROLES
from test_api import client, login


def compute(start, duration, **extra):
    config = CalendarSettings(version=0, timezone='UTC', start_minute=540, end_minute=1020, **extra).model_dump(mode='json')
    return calculate_deadline(config, datetime.fromisoformat(start), duration)


@pytest.mark.parametrize('start,duration,due,skipped', [
    ('2030-01-04T16:00:00+00:00', 120, '2030-01-07T10:00:00+00:00', 2),
    ('2030-01-07T08:00:00+00:00', 60, '2030-01-07T10:00:00+00:00', 0),
    ('2030-01-07T09:00:00+00:00', 480, '2030-01-07T17:00:00+00:00', 0),
    ('2030-01-07T17:00:00+00:00', 1, '2030-01-08T09:01:00+00:00', 0),
    ('2030-01-07T09:00:30+00:00', 1, '2030-01-07T09:01:30+00:00', 0),
    ('2030-01-05T12:00:00+00:00', 60, '2030-01-07T10:00:00+00:00', 2),
])
def test_work_intervals_weekend_and_edges(start, duration, due, skipped):
    result = compute(start, duration)
    assert result['due_at'].isoformat() == due
    assert len(result['skipped_dates']) == skipped
    assert result['elapsed_minutes'] >= duration


def test_holiday_and_working_weekend_override():
    config = [
        {'date': '2030-01-04', 'working': False, 'reason': 'Командный выходной'},
        {'date': '2030-01-05', 'working': True, 'reason': 'Перенос внутри команды'},
    ]
    result = compute('2030-01-04T09:00:00+00:00', 60, overrides=config)
    assert result['due_at'].isoformat() == '2030-01-05T10:00:00+00:00'
    assert result['skipped_dates'] == ['2030-01-04']


def test_moscow_and_midnight_end():
    config = CalendarSettings(version=4, timezone='Europe/Moscow', workweek=[0], start_minute=1380, end_minute=1440).model_dump(mode='json')
    result = calculate_deadline(config, datetime(2030, 1, 7, 20, tzinfo=timezone.utc), 60)
    assert result['due_at'].isoformat() == '2030-01-07T21:00:00+00:00'
    assert result['calendar_version'] == 4
    assert result['elapsed_minutes'] == 60
    # An aware start in another offset is converted rather than relabelled.
    result2 = calculate_deadline(config, datetime.fromisoformat('2030-01-07T23:00:00+03:00'), 60)
    assert result == result2


def test_bounded_horizon_no_work_available():
    config = CalendarSettings(version=0, timezone='UTC', workweek=[0], start_minute=540, end_minute=541).model_dump(mode='json')
    with pytest.raises(ValueError, match='366'):
        calculate_deadline(config, datetime(2030, 1, 7, tzinfo=timezone.utc), 100000)
    with pytest.raises(ValueError, match='часовой пояс'):
        calculate_deadline(config, datetime(2030, 1, 7), 10)


@pytest.mark.parametrize('role', ROLES)
def test_calendar_read_preview_and_role_write(client, role):
    login(client, role)
    response = client.get('/business-calendar')
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    assert response.json()['version'] == 0
    assert client.post('/business-calendar/preview', json={'start_at': '2030-01-04T13:00:00Z', 'work_minutes': 120}).status_code == 200
    saved = client.put('/business-calendar', json=response.json())
    assert saved.status_code == (200 if role in ('head', 'admin') else 403)


def test_config_cas_tenant_audit_and_reset_override(client):
    login(client)
    config = client.get('/business-calendar').json()
    assert client.put('/business-calendar', json={**config, 'version': 1}).status_code == 409
    config['overrides'] = [{'date': '2030-01-07', 'working': False, 'reason': 'Отпуск команды'}]
    saved = client.put('/business-calendar', json=config).json()
    assert saved['version'] == 1
    assert client.put('/business-calendar', json=config).status_code == 409
    preview = client.post('/business-calendar/preview', json={'start_at': '2030-01-07T06:00:00Z', 'work_minutes': 60}).json()
    assert datetime.fromisoformat(preview['due_at']) == datetime.fromisoformat('2030-01-08T07:00:00Z')
    assert preview['calendar_version'] == 1
    saved['overrides'] = []
    assert client.put('/business-calendar', json=saved).json()['version'] == 2
    reset = client.post('/business-calendar/preview', json={'start_at': '2030-01-07T06:00:00Z', 'work_minutes': 60}).json()
    assert datetime.fromisoformat(reset['due_at']) == datetime.fromisoformat('2030-01-07T07:00:00Z')
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head']}
    other = client.get('/business-calendar').json()
    assert other['version'] == 0
    assert client.put('/business-calendar', json=other).status_code == 200
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(BusinessCalendar)).all()) == 2
        audits = db.scalars(select(Audit).where(Audit.action == 'business_calendar.updated')).all()
        assert len(audits) == 3
        assert audits[0].detail['overrides'][0]['reason'] == 'Отпуск команды'


@pytest.mark.parametrize('invalid', [
    {'workweek': []}, {'workweek': [0, 0]}, {'workweek': [7]},
    {'start_minute': 1080, 'end_minute': 540}, {'start_minute': 540, 'end_minute': 540},
    {'start_minute': -1}, {'end_minute': 1441}, {'timezone': 'Asia/Tokyo'},
    {'overrides': [{'date': '2030-02-30', 'working': False, 'reason': 'Дата'}]},
    {'overrides': [{'date': '2030-01-01', 'working': False, 'reason': '   '}]},
    {'overrides': [{'date': '2030-01-01', 'working': False, 'reason': 'A'}, {'date': '2030-01-01', 'working': True, 'reason': 'B'}]},
])
def test_invalid_settings_transaction_unchanged(client, invalid):
    login(client)
    config = client.get('/business-calendar').json()
    assert client.put('/business-calendar', json={**config, **invalid}).status_code == 422
    assert client.get('/business-calendar').json() == config


@pytest.mark.parametrize('invalid', [
    {'start_at': '2030-01-07T09:00:00'}, {'start_at': '1999-01-07T09:00:00Z'},
    {'work_minutes': 0}, {'work_minutes': 100001}, {'work_minutes': 1.5}, {'work_minutes': True},
])
def test_invalid_preview(client, invalid):
    login(client)
    assert client.post('/business-calendar/preview', json={'start_at': '2030-01-07T09:00:00Z', 'work_minutes': 60, **invalid}).status_code == 422
    assert client.get('/business-calendar').json()['version'] == 0


def test_preview_never_persists_config(client):
    login(client)
    result = client.post('/business-calendar/preview', json={'start_at': '2030-01-07T06:00:00Z', 'work_minutes': 60})
    assert result.status_code == 200 and result.headers['cache-control'] == 'no-store'
    with Session(app.state.engine) as db:
        assert not db.scalars(select(BusinessCalendar)).all()
        assert not db.scalars(select(Audit).where(Audit.action == 'business_calendar.updated')).all()


def test_calendar_anonymous_denied(client):
    assert client.get('/business-calendar').status_code == 401
    assert client.put('/business-calendar', json={'version': 0}).status_code == 401
    assert client.post('/business-calendar/preview', json={'start_at': '2030-01-07T09:00:00Z', 'work_minutes': 60}).status_code == 401


def test_api_horizon_failure_and_saved_custom_schedule(client):
    login(client)
    config = client.get('/business-calendar').json()
    config.update(timezone='UTC', workweek=[0], start_minute=540, end_minute=541)
    assert client.put('/business-calendar', json=config).status_code == 200
    impossible = client.post('/business-calendar/preview', json={'start_at': '2030-01-07T09:00:00Z', 'work_minutes': 100000})
    assert impossible.status_code == 422 and '366' in impossible.json()['detail']
    possible = client.post('/business-calendar/preview', json={'start_at': '2030-01-08T09:00:00Z', 'work_minutes': 1}).json()
    assert datetime.fromisoformat(possible['due_at']) == datetime.fromisoformat('2030-01-14T09:01:00Z')
    assert possible['calendar_version'] == 1
