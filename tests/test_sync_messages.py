from apps.api.services import sync_messages
from apps.api.services.marketplace_reports import error_message
from apps.api.connectors.http import ConnectorError
from apps.api.connectors.ads_search import PERFORMANCE_MISSING, SEARCH_UNAVAILABLE, JAM_REQUIRED

GENERIC = 'Ошибка загрузки; проверьте доступ источника'


def test_fixed_connector_messages_are_shown_as_is():
    for text in ('Нет связи с API площадки.', 'Площадка ограничила запросы. Повторите через 719 мин.',
                 'Ответ источника не прошёл проверку (unexpected_response_schema). Прежние данные сохранены.',
                 'Ozon не подключён: Ключ отклонён. Обновите доступ к кабинету Ozon.', PERFORMANCE_MISSING, SEARCH_UNAVAILABLE, JAM_REQUIRED,
                 'Загрузка заняла более 15 минут. Сократите период и повторите.'):
        assert sync_messages.public(text, GENERIC) == text


def test_every_report_error_message_is_public():
    errors = [ConnectorError('x', status) for status in (401, 403, 404, 429, 500)]
    errors += [ConnectorError(code) for code in ('credentials_missing', 'wb_history_limit', 'missing_sheet', 'network_unavailable')]
    for error in errors + [TimeoutError(), RuntimeError('x')]:
        message = error_message(error)
        assert sync_messages.public(message, GENERIC) == message


def test_raw_or_secret_text_is_replaced():
    for text in ('401 Bearer TOKEN-DO-NOT-EXPOSE', 'Нет связи с API площадки https://internal/?token=abc', '{"error": "x"}',
                 'Traceback (most recent call last)', 'Ключ отклонён ' + 'x' * 400):
        assert sync_messages.public(text, GENERIC) == GENERIC
    assert sync_messages.public(None, GENERIC) is None and sync_messages.public('', GENERIC) is None


def test_waiting_reason():
    assert sync_messages.waiting('Площадка ограничила запросы. Повторите через 719 мин.') == 'Площадка ограничила запросы. Следующая попытка запланирована.'
    assert sync_messages.waiting('Нет связи с API площадки.') == 'Нет связи с API площадки. Следующая попытка запланирована.'
    assert sync_messages.waiting(None) is None
