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
