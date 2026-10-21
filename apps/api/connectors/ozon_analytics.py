"""One read-only analytics page for the last two complete weeks."""
import hashlib
import json
from datetime import timedelta
from .http import Method, ResponseError
from .ozon_readonly import CapabilityError, read

# https://docs.ozon.ru/api/seller/#operation/AnalyticsAPI_AnalyticsGetData
# Official swagger snapshot 2026-10-18: <=1000 rows, offset, <=14 metrics,
# at most one request/minute (50/day without Premium Plus). These view/cart
# metrics require Premium Plus/Pro. Direct docs refresh blocked 2026-10-21.
# Live 2026-10-21: HTTP 200 but only 2 values for 4 requested metrics;
# this is NOT a verified full funnel and must not enable its schedule.
ANALYTICS = Method('ozon.funnel', 'POST', '/v1/analytics/data', 'funnel', write=False)
METRICS = ('hits_view_pdp', 'hits_tocart', 'ordered_units', 'revenue')
PAGE = 1000


async def fetch(since, until, checkpoint, client):
    offset = checkpoint.get('offset', 0)
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ResponseError('invalid_analytics_checkpoint')
    data = await read(client, ANALYTICS, {
        'date_from': str(until-timedelta(days=14)), 'date_to': str(until-timedelta(days=1)),
        'metrics': list(METRICS), 'dimension': ['sku', 'day'], 'limit': PAGE, 'offset': offset,
    }, 'funnel')
    result = data.get('result') if isinstance(data, dict) else None
    rows = result.get('data') if isinstance(result, dict) else None
    totals = result.get('totals') if isinstance(result, dict) else None
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ResponseError('unexpected_analytics_schema')
    if not isinstance(totals, list) or len(totals) != len(METRICS) or any(not isinstance(row.get('metrics'), list) or len(row['metrics']) != len(METRICS) for row in rows):
        raise CapabilityError('funnel', 'Для воронки нужны все метрики просмотров, корзин и заказов. Проверьте подписку Ozon Premium Plus / Premium Pro и доступ к метрикам API.')
    fingerprint = hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if rows and fingerprint == checkpoint.get('page_hash'):
        raise ResponseError('pagination_cursor_did_not_advance')
    return [{**row, '_metrics': list(METRICS)} for row in rows], {'offset': offset+len(rows), 'page_hash': fingerprint}, len(rows) < PAGE
