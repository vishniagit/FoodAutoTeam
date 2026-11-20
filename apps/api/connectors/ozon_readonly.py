"""Access and pagination shared by optional read-only Ozon streams."""
from .http import AuthError, NotFoundError, ResponseError

# An optional stream is enabled only after a complete successful capture.
FIRST_CAPTURE_REQUIRED = {'reviews', 'questions', 'funnel', 'promos'}
ACCESS = {
    'reviews': 'Нужна подписка Ozon «Управление отзывами» или Premium Pro и право ключа на чтение отзывов.',
    'questions': 'Нужна подписка Ozon Premium Plus и право ключа на чтение вопросов.',
    'funnel': 'Нужна подписка Ozon Premium Plus / Premium Pro и доступ к метрикам просмотров и корзин.',
    'promos': 'Нужно право ключа Ozon на чтение акций.',
    'promo_items': 'Нужно право ключа Ozon на чтение состава акций.',
}


class CapabilityError(ResponseError):
    """A missing seller capability requires a person, never hourly retries."""

    def __init__(self, kind, reason=None, status=None):
        super().__init__('ozon_' + kind + '_unavailable', status)
        self.message = 'Ozon не подключён: ' + (reason or ACCESS[kind])


async def read(client, method, payload, kind):
    try:
        return await client.request(method, payload)
    except (AuthError, NotFoundError) as error:
        reason = 'Ключ отклонён. Обновите доступ к кабинету Ozon.' if error.status == 401 else None
        if error.status == 404:
            reason = 'Метод чтения недоступен для кабинета. Проверьте актуальность подключения.'
        raise CapabilityError(kind, reason, error.status) from None


def cursor_page(data, key, cursor):
    if not isinstance(data, dict):
        raise ResponseError('unexpected_ozon_response_schema')
    rows, more, last = data.get(key), data.get('has_next'), data.get('last_id', '')
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows) or not isinstance(more, bool):
        raise ResponseError('unexpected_ozon_response_schema')
    if not isinstance(last, str) or more and (not rows or not last or last == cursor):
        raise ResponseError('pagination_cursor_did_not_advance')
    return rows, {'last_id': last}, not more
