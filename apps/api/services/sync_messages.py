"""Sync errors shown to people.

Connectors store fixed Russian messages composed in our code (marketplace_reports.error_message,
marketplace_work, ads_search, ozon_readonly). Only those pass through; anything else (a provider
response, a token, a URL) is replaced with a generic hint.
"""
SAFE_PREFIXES = (
    'Следующая попытка запланирована', 'Ключ отклонён', 'Ключ API не заполнен', 'Площадка ограничила запросы',
    'Метод площадки недоступен', 'Метод чтения недоступен', 'API WB хранит', 'Площадка не вернула', 'В ответе есть валюта',
    'Нет связи с API площадки', 'Ответ площадки не прошёл проверку', 'Ответ источника не прошёл проверку',
    'Загрузка заняла более 15 минут', 'Не удалось загрузить отчёт', 'Ozon не подключён', 'Ozon Performance не подключён',
    'Ozon отдаёт статистику', 'Сначала загрузите', 'Яндекс Маркет', 'Укажите YANDEX_BUSINESS_ID',
    'Структура отчёта Яндекс Маркета', 'Формат недели или месяца', 'Часть отчётов Яндекс Маркета', 'Для полного запаса Ozon',
    'Включите поток', 'Нужна подписка WB', 'WB ограничил доступ',
)
UNSAFE = ('http', '{', '<', 'bearer', 'token', 'secret', '=', '@')
QUOTA = 'Площадка ограничила запросы'


def public(error, fallback):
    if not error:
        return None
    text = ' '.join(str(error).split())
    if len(text) <= 300 and text.startswith(SAFE_PREFIXES) and not any(mark in text.casefold() for mark in UNSAFE):
        return text
    return fallback


def waiting(reason):
    """A retry after a failure says why; a quota message drops its stale "через N мин"."""
    if not reason:
        return None
    if reason.startswith(QUOTA):
        return QUOTA + '. Следующая попытка запланирована.'
    return reason.rstrip('. ') + '. Следующая попытка запланирована.'
