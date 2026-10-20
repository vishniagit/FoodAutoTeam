"""Read-only order history. One durable page per worker lease.

Contracts: dev.wildberries.ru/openapi/reports (supplier/orders),
docs.ozon.ru/api/seller (GetFboPostingList, GetFbsPostingListV3).
Counts are ordered units, excluding cancelled orders, never completed sales.
"""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from .http import Method, ResponseError

WB_ORDERS = Method('wb.orders', 'GET', '/api/v1/supplier/orders', 'sales')
OZON_FBO = Method('ozon.orders-fbo', 'POST', '/v2/posting/fbo/list', 'orders')
OZON_FBS = Method('ozon.orders-fbs', 'POST', '/v3/posting/fbs/list', 'orders')
MOSCOW = ZoneInfo('Europe/Moscow')
PAGE = 1000


async def fetch(provider, since, until, checkpoint, client):
    if provider == 'wb':
        cursor = checkpoint.get('cursor', f'{since}T00:00:00')
        rows = await client.request(WB_ORDERS, {'dateFrom': cursor, 'flag': 0})
        if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
            raise ResponseError('unexpected_orders_schema')
        if not rows: return [], {'cursor': cursor}, True
        stamps = [r.get('lastChangeDate') for r in rows]
        if any(not isinstance(s, str) or not s for s in stamps):
            raise ResponseError('missing_pagination_cursor')
        latest = max(stamps)
        if latest <= cursor:
            if len(rows) < 80000 and all(s == cursor for s in stamps):
                return rows, {'cursor': cursor}, True
            raise ResponseError('pagination_cursor_did_not_advance')
        # WB's page size is approximate: only an empty/boundary page completes it.
        return rows, {'cursor': latest}, False
    schema, offset = checkpoint.get('schema', 'fbo'), checkpoint.get('offset', 0)
    def stamp(day):
        return datetime.combine(day, time.min, MOSCOW).astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    body = {'dir': 'ASC', 'filter': {'since': stamp(since), 'to': stamp(until+timedelta(days=1)), 'status': ''},
            'limit': PAGE, 'offset': offset, 'with': {'analytics_data': False, 'financial_data': False}}
    data = await client.request(OZON_FBO if schema == 'fbo' else OZON_FBS, body)
    result = data.get('result') if isinstance(data, dict) else None
    rows = result if schema == 'fbo' else result.get('postings') if isinstance(result, dict) else None
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise ResponseError('unexpected_orders_schema')
    has_next = result.get('has_next') if isinstance(result, dict) else None
    done = not rows or has_next is False
    if not done and offset+len(rows) >= 20000:
        raise ResponseError('orders_window_limit_exceeded')
    next_page = {'schema': schema, 'offset': offset+len(rows)}
    if done and schema == 'fbo': next_page, done = {'schema': 'fbs', 'offset': 0}, False
    return [{**r, '_schema': schema} for r in rows], next_page, done
