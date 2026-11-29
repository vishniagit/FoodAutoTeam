from contextlib import contextmanager
from datetime import datetime
from math import ceil
import signal
from time import monotonic

import pytest


def pytest_configure(config):
    config.addinivalue_line('markers', 'timeout(seconds): override the 300 second test deadline')
    if hasattr(signal, 'SIGALRM'):
        config.pluginmanager.register(TestDeadline())


class TestDeadline:
    budget = pytest.StashKey()

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_setup(self, item):
        marker = item.get_closest_marker('timeout')
        seconds = 300
        if marker:
            if len(marker.args) != 1 or marker.kwargs or type(marker.args[0]) is not int or marker.args[0] <= 0:
                pytest.fail('Use @pytest.mark.timeout(seconds) with a positive integer.')
            seconds = marker.args[0]
        item.stash[self.budget] = (seconds, monotonic() + seconds)
        with self.alarm(item, 'setup'):
            yield

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_call(self, item):
        with self.alarm(item, 'call'):
            yield

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_teardown(self, item):
        with self.alarm(item, 'teardown'):
            yield

    @contextmanager
    def alarm(self, item, phase):
        if self.budget not in item.stash:
            yield
            return
        seconds, deadline = item.stash[self.budget]
        remaining = ceil(deadline - monotonic())

        def expire(_signum, _frame):
            pytest.fail(f'Test timed out after {seconds} s ({phase}): {item.nodeid}', pytrace=True)

        if remaining <= 0:
            if phase != 'teardown':
                expire(None, None)
            # Let fixture finalizers run even if setup or the test used the budget.
            remaining = 10
        previous_handler = signal.signal(signal.SIGALRM, expire)
        previous_alarm = signal.alarm(remaining)
        started = monotonic()
        try:
            yield
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous_handler)
            if previous_alarm:
                signal.alarm(max(1, ceil(previous_alarm - (monotonic() - started))))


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
