import pytest


@pytest.fixture(autouse=True)
def fresh_report_cache():
    """Each test starts without reports cached by an earlier one."""
    from apps.api.services import report_cache
    report_cache.clear()
    yield
