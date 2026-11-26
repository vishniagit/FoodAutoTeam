"""A single failed sync attempt with fresh data is not «устарел или синхронизация упала» (prod 26.11)."""
from datetime import timedelta
from apps.api.models import now
from apps.api.services import attention_rules, dd2_attention


def settings():
    return attention_rules.Thresholds(version=0, rules=dict(attention_rules.DEFAULTS), targets={},
                                      freshness_days=dict(attention_rules.FRESHNESS_DAYS))


def row(age, error='Нет связи с API площадки.'):
    return {'kind': 'questions', 'state': 'error' if error else 'ok', 'error': error, 'last_success_at': now() - age}


def test_transient_error_with_fresh_data_is_not_critical():
    assert dd2_attention.sync(settings(), row(timedelta(minutes=35)), now()) is None


def test_error_that_outlives_fresh_data_is_critical():
    signal = dd2_attention.sync(settings(), row(timedelta(hours=7)), now())
    assert signal and signal.level == 'critical' and signal.rule == 'stale'


def test_never_loaded_stream_with_error_is_critical():
    signal = dd2_attention.sync(settings(), {'kind': 'questions', 'state': 'error', 'error': 'x', 'last_success_at': None}, now())
    assert signal and signal.level == 'critical'
