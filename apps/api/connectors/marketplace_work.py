"""One resumable read per call. The worker owns durable pagination and limits."""
import os
import base64
import json
from datetime import date, datetime, time, timedelta, timezone
from .http import LocalLimiter, Method, ResponseError, SafeHTTPClient
from .marketplace_sales import WB_SALES, OZON_ACCRUALS, WB_CARDS, OZON_PRODUCTS, configured, metadata

WB_STOCKS = Method('wb.stocks', 'POST', '/api/analytics/v1/stocks-report/wb-warehouses', 'stocks')
WB_FINANCE = Method('wb.finance', 'POST', '/api/finance/v1/sales-reports/detailed', 'finance')
OZON_LIST = Method('ozon.catalog', 'POST', '/v3/product/list', 'catalog')
# Card content (description, composition, nutrition, video); read-only,
# verified against the connected account, 2026-10-13.
OZON_ATTRIBUTES = Method('ozon.attributes', 'POST', '/v4/product/info/attributes', 'catalog')
ATTRIBUTES_PAGE = 1000
# Ozon's own content score per SKU with what to fill; read-only, verified 2026-10-13.
OZON_RATING = Method('ozon.content_rating', 'POST', '/v1/product/rating-by-sku', 'catalog')
RATING_PAGE = 100


def content_row(raw):
    """Ozon catalog pages also hold card attributes and content scores; they
    are not listing rows and create no offers."""
    return 'attributes' in raw or 'groups' in raw
# WB statistics returns at most ~80 000 rows per response.
WB_SALES_PAGE = 80000
OZON_STOCKS = Method('ozon.stocks', 'POST', '/v1/analytics/stocks', 'stocks')
WB_FEEDBACKS = Method('wb.feedbacks', 'GET', '/api/v1/feedbacks', 'reviews')
# WB feedbacks: skip+take <= 199 990; 5 000 per page exceeds the 20 s read
# timeout for a large cabinet, 1 000 does not.
WB_FEEDBACKS_PAGE = 1000
# Buyer questions; same API and limits as feedbacks, skip+take <= 10 000.
WB_QUESTIONS = Method('wb.questions', 'GET', '/api/v1/questions', 'questions')
WB_PRICES = Method('wb.prices', 'GET', '/api/v2/list/goods/filter', 'prices')
OZON_PRICES = Method('ozon.prices', 'POST', '/v5/product/info/prices', 'prices')
PRICES_PAGE = 1000
# Verified with a read-only recorded FBO account response, 2026-10-11.
CONTRACTS = {
    ('wb', 'sales'): ('https://statistics-api.wildberries.ru', WB_SALES, 61),
    ('wb', 'catalog'): ('https://content-api.wildberries.ru', WB_CARDS, 1),
    ('wb', 'stocks'): ('https://seller-analytics-api.wildberries.ru', WB_STOCKS, 21),
    ('wb', 'finance'): ('https://finance-api.wildberries.ru', WB_FINANCE, 61),
    # Read-only; verified against the connected account, 2026-10-11. Faster
    # paging got a multi-minute 429 lockout from WB.
    ('wb', 'reviews'): ('https://feedbacks-api.wildberries.ru', WB_FEEDBACKS, 30),
    # Read-only; the contract is checked on the first live load (2026-10-13).
    ('wb', 'questions'): ('https://feedbacks-api.wildberries.ru', WB_QUESTIONS, 30),
    # Current prices; read-only, verified against the connected accounts, 2026-10-12.
    ('wb', 'prices'): ('https://discounts-prices-api.wildberries.ru', WB_PRICES, 6),
    ('ozon', 'sales'): ('https://api-seller.ozon.ru', OZON_ACCRUALS, 1),
    ('ozon', 'finance'): ('https://api-seller.ozon.ru', OZON_ACCRUALS, 1),
    ('ozon', 'catalog'): ('https://api-seller.ozon.ru', OZON_LIST, 1),
    ('ozon', 'stocks'): ('https://api-seller.ozon.ru', OZON_STOCKS, 1),
    ('ozon', 'prices'): ('https://api-seller.ozon.ru', OZON_PRICES, 1),
}


def request_interval(provider, kind):
    """Pacing only; decoded claims never authorize access to application data."""
    if provider == 'wb' and kind == 'sales':
        try:
            encoded = os.environ.get('WB_API_TOKEN', '').split('.')[1]
            claims = json.loads(base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))
            if isinstance(claims, dict) and claims.get('acc') == 1:
                # Conservative pacing for the basic token: this connected
                # account returned a two-hour cooldown on statistics requests.
                return 7201
        except (IndexError, ValueError, TypeError):
            pass
    return CONTRACTS[provider, kind][2]


def response_list(data, key=None):
    if key:
        for part in key.split('.'):
            if not isinstance(data, dict): raise ResponseError('unexpected_response_schema')
            data = data.get(part)
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise ResponseError('unexpected_response_schema')
    return data


def client_for(provider, kind):
    if not configured(provider): raise ResponseError('credentials_missing')
    if (provider, kind) not in CONTRACTS: raise ResponseError('contract_not_verified')
    base, _, _ = CONTRACTS[provider, kind]
    headers = {'Authorization': os.environ['WB_API_TOKEN']} if provider == 'wb' else {
        'Client-Id': os.environ['OZON_CLIENT_ID'], 'Api-Key': os.environ['OZON_API_KEY']}
    # Persistent reservations enforce the actual interval; transport never sleeps.
    return SafeHTTPClient(account_key=provider, base_url=base, headers=headers,
                          limiter=LocalLimiter(0), metadata_hook=metadata, attempts=1)


async def fetch_page(provider, kind, since, until, checkpoint, *, client=None):
    if (provider, kind) not in CONTRACTS: raise ResponseError('contract_not_verified')
    owned = client is None
    client = client or client_for(provider, kind)
    try:
        if provider == 'wb':
            if kind == 'sales':
                # flag=0 returns every row whose lastChangeDate >= dateFrom, so
                # one request covers the whole window up to now. The basic WB
                # token allows roughly one statistics request per two hours;
                # per-day requests would need a week for 90 days of history.
                # Rows dated outside [since, until] are dropped by wb_rows.
                cursor = checkpoint.get('cursor', f'{since}T00:00:00')
                rows = response_list(await client.request(WB_SALES, {'dateFrom': cursor, 'flag': 0}))
                if len(rows) < WB_SALES_PAGE: return rows, {'cursor': cursor}, True
                next_cursor = rows[-1].get('lastChangeDate')
                if not isinstance(next_cursor, str) or next_cursor <= cursor: raise ResponseError('pagination_cursor_did_not_advance')
                return rows, {'cursor': next_cursor}, False
            if kind == 'stocks':
                offset = checkpoint.get('offset', 0)
                rows = response_list(await client.request(WB_STOCKS, {'limit': 10000, 'offset': offset}), 'data.items')
                return rows, {'offset': offset+len(rows)}, len(rows) < 10000
            if kind == 'prices':
                offset = checkpoint.get('offset', 0)
                rows = response_list(await client.request(WB_PRICES, {'limit': PRICES_PAGE, 'offset': offset}), 'data.listGoods')
                return rows, {'offset': offset+len(rows)}, len(rows) < PRICES_PAGE
            if kind in ('reviews', 'questions'):
                # All unanswered feedbacks (questions) first, then answered
                # ones created since the window start.
                method, key, limit = (WB_FEEDBACKS, 'data.feedbacks', 199990) if kind == 'reviews' else (WB_QUESTIONS, 'data.questions', 10000)
                answered, skip = checkpoint.get('answered', False), checkpoint.get('skip', 0)
                params = {'isAnswered': 'true' if answered else 'false', 'take': WB_FEEDBACKS_PAGE, 'skip': skip, 'order': 'dateDesc'}
                if answered: params['dateFrom'] = int(datetime.combine(since, time.min, tzinfo=timezone.utc).timestamp())
                rows = response_list(await client.request(method, params), key)
                if len(rows) == WB_FEEDBACKS_PAGE:
                    if skip+2*WB_FEEDBACKS_PAGE > limit: raise ResponseError('review_page_limit')
                    return rows, {'answered': answered, 'skip': skip+len(rows)}, False
                if not answered: return rows, {'answered': True, 'skip': 0}, False
                return rows, {'answered': True, 'skip': skip+len(rows)}, True
            if kind == 'finance':
                cursor = checkpoint.get('rrdId', 0)
                rows = response_list(await client.request(WB_FINANCE, {'dateFrom': str(since), 'dateTo': str(until),
                    'period': 'daily', 'limit': 10000, 'rrdId': cursor}))
                if not rows: return rows, checkpoint, True
                next_cursor = rows[-1].get('rrdId')
                if not isinstance(next_cursor, int) or next_cursor <= cursor: raise ResponseError('pagination_cursor_did_not_advance')
                return rows, {'rrdId': next_cursor}, False
            cursor = {'limit': 100, **checkpoint}
            data = await client.request(WB_CARDS, {'settings': {'sort': {'ascending': False}, 'cursor': cursor, 'filter': {'withPhoto': -1}}})
            rows = response_list(data, 'cards')
            page_cursor = data.get('cursor') or {}
            if not rows or page_cursor.get('total', 0) < 100: return rows, checkpoint, True
            next_cursor = {key: page_cursor.get(key) for key in ('updatedAt', 'nmID')}
            if not all(next_cursor.values()) or next_cursor == checkpoint: raise ResponseError('pagination_cursor_did_not_advance')
            return rows, next_cursor, False
        if kind == 'stocks':
            skus = checkpoint.get('skus', [])
            offset = checkpoint.get('offset', 0)
            if not skus: raise ResponseError('catalog_required_for_stocks')
            rows = response_list(await client.request(OZON_STOCKS, {'skus': [int(value) for value in skus[offset:offset+100]]}), 'items')
            return rows, {'skus': skus, 'offset': offset+100}, offset+100 >= len(skus)
        if kind == 'prices':
            cursor = checkpoint.get('cursor', '')
            data = await client.request(OZON_PRICES, {'filter': {'visibility': 'ALL'}, 'limit': PRICES_PAGE, 'cursor': cursor})
            rows = response_list(data, 'items')
            next_cursor = data.get('cursor') or ''
            if len(rows) < PRICES_PAGE or not next_cursor: return rows, {'cursor': next_cursor}, True
            if next_cursor == cursor: raise ResponseError('pagination_cursor_did_not_advance')
            return rows, {'cursor': next_cursor}, False
        if kind in ('sales', 'finance'):
            day = date.fromisoformat(checkpoint.get('day', str(since)))
            cursor = checkpoint.get('last_id', '')
            data = await client.request(OZON_ACCRUALS, {'date': str(day), 'last_id': cursor})
            rows = response_list(data, 'accruals')
            next_cursor = data.get('last_id')
            if next_cursor not in (None, ''):
                if not isinstance(next_cursor, str) or next_cursor == cursor: raise ResponseError('pagination_cursor_did_not_advance')
                return rows, {'day': str(day), 'last_id': next_cursor}, False
            return rows, {'day': str(day+timedelta(days=1)), 'last_id': ''}, day >= until
        # Full catalog enumeration, including invisible/archived offers. Each
        # info request is a separate durable step with its own reservation.
        if checkpoint.get('stage') == 'info':
            data = await client.request(OZON_PRODUCTS, {'product_id': checkpoint['product_ids']})
            rows = response_list(data, 'items')
            # After the last listing page the card content follows.
            if checkpoint['done']: return rows, {'stage': 'attributes', 'last_id': ''}, False
            return rows, {'last_id': checkpoint['next_id']}, False
        if checkpoint.get('stage') == 'attributes':
            cursor = checkpoint.get('last_id', '')
            data = await client.request(OZON_ATTRIBUTES, {'filter': {'visibility': 'ALL'}, 'limit': ATTRIBUTES_PAGE, 'last_id': cursor})
            rows = response_list(data, 'result')
            next_id = data.get('last_id') or ''
            skus = checkpoint.get('skus', [])+[row['sku'] for row in rows if isinstance(row.get('sku'), int) and row['sku'] > 0 and not row.get('is_archived')]
            # The content score is requested for the SKUs seen in the attributes.
            if len(rows) < ATTRIBUTES_PAGE or not next_id:
                return rows, {'stage': 'rating', 'skus': skus, 'offset': 0}, not skus
            if next_id == cursor: raise ResponseError('pagination_cursor_did_not_advance')
            return rows, {'stage': 'attributes', 'last_id': next_id, 'skus': skus}, False
        if checkpoint.get('stage') == 'rating':
            skus, offset = checkpoint['skus'], checkpoint.get('offset', 0)
            data = await client.request(OZON_RATING, {'skus': skus[offset:offset+RATING_PAGE]})
            rows = response_list(data, 'products')
            return rows, {'stage': 'rating', 'skus': skus, 'offset': offset+RATING_PAGE}, offset+RATING_PAGE >= len(skus)
        cursor = checkpoint.get('last_id', '')
        data = await client.request(OZON_LIST, {'filter': {'visibility': 'ALL'}, 'last_id': cursor, 'limit': 1000})
        rows = response_list(data, 'result.items')
        result = data['result']
        # Ozon returns a last_id on the last page too: the listing ends with an
        # empty page, and the card content follows.
        if not rows: return [], {'stage': 'attributes', 'last_id': ''}, False
        product_ids = [str(row['product_id']) for row in rows if row.get('product_id')]
        if len(product_ids) != len(rows): raise ResponseError('missing_product_id')
        next_id = result.get('last_id', '')
        if next_id and next_id == cursor: raise ResponseError('pagination_cursor_did_not_advance')
        return [], {'stage': 'info', 'product_ids': product_ids, 'next_id': next_id, 'done': not next_id}, False
    finally:
        if owned: await client.close()
