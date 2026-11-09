import pytest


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
