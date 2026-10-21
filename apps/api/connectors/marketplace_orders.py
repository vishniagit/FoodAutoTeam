"""Read-only order history. One durable page per worker lease.

Contracts: dev.wildberries.ru/openapi/reports (supplier/orders),
docs.ozon.ru/api/seller (PostingFboList, PostingFbsList).
Ozon v3 FBO/v4 FBS cursor contracts verified against the account, 2026-10-20.
Counts are ordered units, excluding cancelled orders, never completed sales.
"""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from .http import Method, ResponseError
from .marketplace_statistics import WB_STATISTICS_PAGE

WB_ORDERS = Method('wb.orders', 'GET', '/api/v1/supplier/orders', 'sales')
OZON_FBO = Method('ozon.orders-fbo', 'POST', '/v3/posting/fbo/list', 'orders')
OZON_FBS = Method('ozon.orders-fbs', 'POST', '/v4/posting/fbs/list', 'orders')
MOSCOW = ZoneInfo('Europe/Moscow')
PAGE = 100  # Current FBO v3 validates 1..100; also accepted by FBS v4.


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
            if len(rows) < WB_STATISTICS_PAGE and all(s == cursor for s in stamps):
                return rows, {'cursor': cursor}, True
            raise ResponseError('pagination_cursor_did_not_advance')
        # A short page completes this capture even while new orders keep coming.
        # The next scheduled capture rechecks recent changes and deduplicates srid.
        return rows, {'cursor': latest}, len(rows) < WB_STATISTICS_PAGE
    schema, cursor = checkpoint.get('schema', 'fbo'), checkpoint.get('cursor', '')
    if schema not in ('fbo', 'fbs') or not isinstance(cursor, str):
        raise ResponseError('invalid_orders_checkpoint')
    def stamp(day):
        return datetime.combine(day, time.min, MOSCOW).astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    body = {'sort_dir': 'asc', 'filter': {'since': stamp(since), 'to': stamp(until+timedelta(days=1))},
            'limit': PAGE, 'cursor': cursor, 'with': {'analytics_data': False, 'financial_data': False}}
    data = await client.request(OZON_FBO if schema == 'fbo' else OZON_FBS, body)
    rows = data.get('postings') if isinstance(data, dict) else None
    has_next = data.get('has_next') if isinstance(data, dict) else None
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows) or not isinstance(has_next, bool):
        raise ResponseError('unexpected_orders_schema')
    next_cursor = data.get('cursor', '')
    if not isinstance(next_cursor, str) or has_next and (not rows or not next_cursor or next_cursor == cursor):
        raise ResponseError('pagination_cursor_did_not_advance')
    done = not has_next
    next_page = {'schema': schema, 'cursor': next_cursor}
    if done and schema == 'fbo': next_page, done = {'schema': 'fbs', 'cursor': ''}, False
    return [{**r, '_schema': schema} for r in rows], next_page, done
