"""Single-page reads from the WB and Ozon promotion member lists."""
from .http import Method, ResponseError
from .ozon_readonly import read

WB_CALENDAR_HOST = 'https://dp-calendar-api.wildberries.ru'
WB_ITEMS = Method('wb.promo_items', 'GET', '/api/v1/calendar/promotions/nomenclatures', 'promo_calendar')
OZON_PRODUCTS = Method('ozon.promo_products', 'POST', '/v2/actions/products', 'promo_items')
OZON_CANDIDATES = Method('ozon.promo_candidates', 'POST', '/v2/actions/candidates', 'promo_items')
WB_LIMIT, OZON_LIMIT = 1000, 100


async def fetch(provider, checkpoint, client):
    from .marketplace_work import response_list

    promo_id, joined = int(checkpoint['promo_id']), checkpoint['in_action']
    if provider == 'wb':
        offset = checkpoint.get('offset', 0)
        try:
            data = await client.request(WB_ITEMS, {'promotionID': promo_id, 'inAction': str(joined).lower(),
                                                   'limit': WB_LIMIT, 'offset': offset})
        except ResponseError as error:
            if error.status != 422:
                raise
            return [], {**checkpoint, 'unavailable': True}, True
        rows = response_list(data, 'data.nomenclatures')
        if len(rows) > WB_LIMIT:
            raise ResponseError('unexpected_promo_page_size')
        return rows, {**checkpoint, 'offset': offset + len(rows)}, len(rows) < WB_LIMIT

    cursor = checkpoint.get('last_id', '')
    request = {'action_id': promo_id, 'limit': OZON_LIMIT, 'last_id': cursor}
    data = await read(client, OZON_PRODUCTS if joined else OZON_CANDIDATES, request, 'promo_items')
    rows = response_list(data, 'products')
    total, following = data.get('total'), data.get('last_id', '')
    count = checkpoint.get('count', 0) + len(rows)
    if type(total) is not int or total < 0 or not isinstance(following, str) or len(rows) > OZON_LIMIT:
        raise ResponseError('unexpected_promo_page')
    done = count >= total
    if not done and (not rows or not following or following == cursor):
        raise ResponseError('pagination_cursor_did_not_advance')
    return rows, {**checkpoint, 'last_id': following, 'count': count}, done
