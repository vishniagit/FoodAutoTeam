import pytest
from datetime import datetime


@pytest.fixture(params=[
    '2026-11-21T12:00:00+03:00',
    '2026-11-22T12:00:00+03:00',
    '2026-11-25T00:30:00+03:00',
    '2026-11-25T23:50:00+03:00',
    '2026-11-30T12:00:00+03:00',
], ids=['saturday', 'sunday', 'moscow-midnight', 'moscow-late', 'month-end'])
def moscow_instant(request):
    return datetime.fromisoformat(request.param)


@pytest.fixture(autouse=True)
def telegram_polling_is_opt_in_for_tests(monkeypatch):
    """Local server flags must never start a real bot consumer in unit tests."""
    monkeypatch.setenv('TELEGRAM_REPORT_MENU_ENABLED','false')


@pytest.fixture(autouse=True)
def fresh_report_cache():
    """Each test starts without reports cached by an earlier one."""
    from apps.api.services import report_cache
    report_cache.clear()
    yield
