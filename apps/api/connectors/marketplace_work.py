"""One resumable read per call. The worker owns durable pagination and limits."""
import os
import base64
import json
from datetime import date, datetime, time, timedelta, timezone
from . import ads_search, promo_items
from .marketplace_orders import WB_ORDERS, OZON_FBO
from .marketplace_statistics import WB_STATISTICS_PAGE
from .ozon_reviews import REVIEWS as OZON_REVIEWS
from .ozon_questions import QUESTIONS as OZON_QUESTIONS
from .ozon_analytics import ANALYTICS as OZON_ANALYTICS
from .ozon_promos import PROMOS as OZON_PROMOS
from .http import LocalLimiter, Method, ResponseError, SafeHTTPClient
from .marketplace_sales import WB_SALES, OZON_ACCRUALS, WB_CARDS, OZON_PRODUCTS, configured, metadata, wb_token

# Stock by product on WB warehouses. The per-warehouse report
# (/api/analytics/v1/stocks-report/wb-warehouses) is closed to a basic token;
# this one allows 2 requests per hour. No warehouse detail: one total per item.
WB_STOCKS = Method('wb.stocks', 'POST', '/api/v2/stocks-report/products/products', 'stocks')
WB_STOCKS_PAGE = 1000
# Sales funnel by product, last 7 full days against the 7 before; basic token 2/h.
WB_FUNNEL = Method('wb.funnel', 'POST', '/api/analytics/v3/sales-funnel/products', 'funnel')
WB_FUNNEL_DAYS = Method('wb.funnel_days', 'POST', '/api/analytics/v3/sales-funnel/products/history', 'funnel_days')
WB_FUNNEL_BATCH = 20
WB_FINANCE = Method('wb.finance', 'POST', '/api/finance/v1/sales-reports/detailed', 'finance')
# The method's maximum page. A 30-day window is ~15 000 rows, so one request
# reads it whole: the basic token allows only 2 requests a day, 12 h apart.
WB_FINANCE_PAGE = 100000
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
OZON_STOCKS = Method('ozon.stocks', 'POST', '/v1/analytics/stocks', 'stocks')
WB_FEEDBACKS = Method('wb.feedbacks', 'GET', '/api/v1/feedbacks', 'reviews')
# WB feedbacks: skip+take <= 199 990; 5 000 per page exceeds the 20 s read
# timeout for a large cabinet, 1 000 does not.
WB_FEEDBACKS_PAGE = 1000
# Buyer questions; same API and limits as feedbacks, skip+take <= 10 000.
WB_QUESTIONS = Method('wb.questions', 'GET', '/api/v1/questions', 'questions')
# Ads: campaign list, then statistics by campaign, day and product. A basic
# token gets one statistics request per hour (4 lists per hour).
WB_ADS_LIST = Method('wb.ads_list', 'GET', '/adv/v1/promotion/count', 'ads')
WB_ADS_STATS = Method('wb.ads_stats', 'GET', '/adv/v3/fullstats', 'ads')
ADS_PAGE = 50
# 9 — active, 11 — paused, 7 — completed (spend only while it ran).
ADS_STATUSES = (9, 11, 7)
# Promo calendar: promos for the next 60 days, then their details with how
# many of our items are in and out. A basic token: 1 request per hour.
WB_PROMOS = Method('wb.promos', 'GET', '/api/v1/calendar/promotions', 'promo_calendar')
WB_PROMO_DETAILS = Method('wb.promo_details', 'GET', '/api/v1/calendar/promotions/details', 'promo_calendar')
PROMOS_DAYS, PROMO_IDS = 60, 100
WB_PRICES = Method('wb.prices', 'GET', '/api/v2/list/goods/filter', 'prices')
OZON_PRICES = Method('ozon.prices', 'POST', '/v5/product/info/prices', 'prices')
PRICES_PAGE = 1000
# Verified with a read-only recorded FBO account response, 2026-10-11.
CONTRACTS = {
    ('wb', 'orders'): ('https://statistics-api.wildberries.ru', WB_ORDERS, 61),
    ('ozon', 'orders'): ('https://api-seller.ozon.ru', OZON_FBO, 1),
    ('wb', 'sales'): ('https://statistics-api.wildberries.ru', WB_SALES, 61),
    ('wb', 'catalog'): ('https://content-api.wildberries.ru', WB_CARDS, 1),
    ('wb', 'stocks'): ('https://seller-analytics-api.wildberries.ru', WB_STOCKS, 1801),
    # Read-only; the contract is checked on the first live load (2026-10-13).
    ('wb', 'funnel'): ('https://seller-analytics-api.wildberries.ru', WB_FUNNEL, 1801),
    ('wb', 'funnel_days'): ('https://seller-analytics-api.wildberries.ru', WB_FUNNEL_DAYS, 21),
    # Read-only; the contract is checked on the first live load (2026-10-13).
    ('wb', 'promos'): (promo_items.WB_CALENDAR_HOST, WB_PROMOS, 3601),
    ('wb', 'promo_items'): (promo_items.WB_CALENDAR_HOST, promo_items.WB_ITEMS, 3601),
    ('wb', 'finance'): ('https://finance-api.wildberries.ru', WB_FINANCE, 61),
    # Read-only; verified against the connected account, 2026-10-11. Faster
    # paging got a multi-minute 429 lockout from WB.
    ('wb', 'reviews'): ('https://feedbacks-api.wildberries.ru', WB_FEEDBACKS, 30),
    # Read-only; the contract is checked on the first live load (2026-10-13).
    ('wb', 'questions'): ('https://feedbacks-api.wildberries.ru', WB_QUESTIONS, 30),
    # Current prices; read-only, verified against the connected accounts, 2026-10-12.
    ('wb', 'prices'): ('https://discounts-prices-api.wildberries.ru', WB_PRICES, 6),
    # Read-only; campaign list verified 2026-10-13, statistics on the first load.
    ('wb', 'ads'): ('https://advert-api.wildberries.ru', WB_ADS_STATS, 3601),
    ('ozon', 'sales'): ('https://api-seller.ozon.ru', OZON_ACCRUALS, 1),
    ('ozon', 'finance'): ('https://api-seller.ozon.ru', OZON_ACCRUALS, 1),
    ('ozon', 'catalog'): ('https://api-seller.ozon.ru', OZON_LIST, 1),
    ('ozon', 'stocks'): ('https://api-seller.ozon.ru', OZON_STOCKS, 1),
    ('ozon', 'prices'): ('https://api-seller.ozon.ru', OZON_PRICES, 1),
    ('ozon', 'reviews'): ('https://api-seller.ozon.ru', OZON_REVIEWS, 1),
    ('ozon', 'questions'): ('https://api-seller.ozon.ru', OZON_QUESTIONS, 1),
    ('ozon', 'funnel'): ('https://api-seller.ozon.ru', OZON_ANALYTICS, 61),
    ('ozon', 'promos'): ('https://api-seller.ozon.ru', OZON_PROMOS, 1),
    ('ozon', 'promo_items'): ('https://api-seller.ozon.ru', promo_items.OZON_PRODUCTS, 1),
}
for _kind in ('catalog', 'orders', 'stocks', 'prices', 'sales', 'finance', 'funnel', 'payments', 'ads', 'promos', 'reviews', 'questions'):
    CONTRACTS['ym', _kind] = ('https://api.partner.market.yandex.ru',
        Method('ym.'+_kind, 'POST', '/v2/campaigns', _kind), 120 if _kind in ('funnel','payments','ads') else 10 if _kind in ('sales', 'finance') else 4 if _kind == 'questions' else 2)


CONTRACTS.update(ads_search.CONTRACTS)


# Streams whose WB methods share one limit. Feedbacks and questions share the
# category limit (5 an hour). Statistics orders and sales have separate
# per-method limits for the basic token (orders 1 per 3 h, sales 1 per 2 h;
# WB OpenAPI reports.json, 2026-11), so they no longer wait for each other.
WB_CATEGORIES = {'reviews': 'feedbacks', 'questions': 'feedbacks',
                 'promos': promo_items.WB_CALENDAR_HOST, 'promo_items': promo_items.WB_CALENDAR_HOST}


def wb_peers(kind):
    """Other WB stream kinds whose requests count against the same category limit."""
    category = WB_CATEGORIES.get(kind)
    return tuple(other for other, value in WB_CATEGORIES.items() if value == category and other != kind) if category else ()


def basic_wb_token():
    """Pacing only; decoded claims never authorize access to application data."""
    try:
        encoded = wb_token().split('.')[1]
        claims = json.loads(base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))
        return isinstance(claims, dict) and claims.get('acc') == 1
    except (IndexError, ValueError, TypeError):
        return False


def request_interval(provider, kind):
    if (provider, kind) == ('wb', 'funnel_days') and basic_wb_token():
        return 1801
    if provider == 'wb' and kind in ('sales', 'orders', 'finance') and basic_wb_token():
        # Basic-token limits (WB OpenAPI, 2026-11): supplier/sales 1 per 2 h,
        # supplier/orders 1 per 3 h, finance sales-reports/detailed 2 a day
        # 12 h apart. One second of margin each.
        return {'sales': 7201, 'orders': 10801, 'finance': 43201}[kind]
    if provider == 'wb' and kind in ('reviews', 'questions') and basic_wb_token():
        # Feedbacks and Questions, basic token: 5 requests an hour, one per
        # 12 minutes, burst 1 (WB OpenAPI user-communication, 2026-10-18).
        return 721
    return CONTRACTS[provider, kind][2]


def response_list(data, key=None):
    if key:
        for part in key.split('.'):
            if not isinstance(data, dict): raise ResponseError('unexpected_response_schema')
            data = data.get(part)
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise ResponseError('unexpected_response_schema')
    return data


def wb_stock_row(item):
    """A product of the WB stock report in the shape of a warehouse row: one
    row for all WB warehouses together."""
    metrics = item.get('metrics') or {}
    if isinstance(metrics, list): metrics = {k: v for part in metrics if isinstance(part, dict) for k, v in part.items()}
    if not isinstance(metrics, dict) or not item.get('nmID'): raise ResponseError('unexpected_response_schema')
    return {'nmId': item['nmID'], 'chrtId': 'all', 'warehouseId': 'wb', 'warehouseName': 'Склады WB',
            'quantity': metrics.get('stockCount'), 'inWayToClient': metrics.get('toClientCount'), 'inWayFromClient': metrics.get('fromClientCount'),
            'vendorCode': item.get('vendorCode'), 'name': item.get('name'),
            'report': {k: metrics.get(k) for k in ('availability', 'saleRate', 'avgOrders', 'ordersCount', 'officeMissingTime',
                                                   'lostOrdersCount', 'lostOrdersSum', 'avgStockTurnover', 'buyoutPercent')}}


def client_for(provider, kind):
    if provider == 'ym':
        from .yandex_market import client_for as yandex_client
        if (provider, kind) not in CONTRACTS: raise ResponseError('contract_not_verified')
        return yandex_client()
    if not (wb_token(kind) if provider == 'wb' else configured(provider)): raise ResponseError('credentials_missing')
    if (provider, kind) not in CONTRACTS: raise ResponseError('contract_not_verified')
    base, _, _ = CONTRACTS[provider, kind]
    headers = {'Authorization': wb_token(kind)} if provider == 'wb' else {
        'Client-Id': os.environ['OZON_CLIENT_ID'], 'Api-Key': os.environ['OZON_API_KEY']}
    # Persistent reservations enforce the actual interval; transport never sleeps.
    return SafeHTTPClient(account_key=provider, base_url=base, headers=headers,
                          limiter=LocalLimiter(0), metadata_hook=metadata, attempts=1)


async def fetch_page(provider, kind, since, until, checkpoint, *, client=None):
    if (provider, kind) not in CONTRACTS: raise ResponseError('contract_not_verified')
    if (provider, kind) == ('wb', 'funnel_days') and not checkpoint.get('ids'):
        return [], checkpoint, True
    if (provider, kind) in ads_search.CONTRACTS:
        owned = client is None
        if owned:
            client = await ads_search.performance_client() if provider == 'ozon' else client_for(provider, kind)
        try:
            return await ads_search.fetch(provider, kind, since, until, checkpoint, client)
        finally:
            if owned:
                await client.close()
    if provider == 'ym':
        from .yandex_market import fetch
        return await fetch(kind, since, until, checkpoint, client=client)
    owned = client is None
    client = client or client_for(provider, kind)
    try:
        if kind == 'promo_items':
            return await promo_items.fetch(provider, checkpoint, client)
        if kind == 'orders':
            from .marketplace_orders import fetch
            return await fetch(provider, since, until, checkpoint, client)
        if provider == 'ozon' and kind == 'reviews':
            from .ozon_reviews import fetch
            return await fetch(since, until, checkpoint, client)
        if provider == 'ozon' and kind == 'questions':
            from .ozon_questions import fetch
            return await fetch(since, until, checkpoint, client)
        if provider == 'ozon' and kind == 'funnel':
            from .ozon_analytics import fetch
            return await fetch(since, until, checkpoint, client)
        if provider == 'ozon' and kind == 'promos':
            from .ozon_promos import fetch
            return await fetch(since, until, checkpoint, client)
        if provider == 'wb':
            if kind == 'sales':
                # flag=0 returns every row whose lastChangeDate >= dateFrom, so
                # one request covers the whole window up to now. The basic WB
                # token allows roughly one statistics request per two hours;
                # per-day requests would need a week for 90 days of history.
                # Rows dated outside [since, until] are dropped by wb_rows.
                cursor = checkpoint.get('cursor', f'{since}T00:00:00')
                rows = response_list(await client.request(WB_SALES, {'dateFrom': cursor, 'flag': 0}))
                if len(rows) < WB_STATISTICS_PAGE: return rows, {'cursor': cursor}, True
                next_cursor = rows[-1].get('lastChangeDate')
                if not isinstance(next_cursor, str) or next_cursor <= cursor: raise ResponseError('pagination_cursor_did_not_advance')
                return rows, {'cursor': next_cursor}, False
            if kind == 'stocks':
                offset = checkpoint.get('offset', 0)
                body = {'currentPeriod': {'start': str(until-timedelta(days=27)), 'end': str(until)}, 'stockType': 'wb', 'skipDeletedNm': True,
                        'availabilityFilters': ['deficient', 'actual', 'balanced', 'nonActual', 'nonLiquid', 'invalidData'],
                        'orderBy': {'field': 'stockCount', 'mode': 'desc'}, 'limit': WB_STOCKS_PAGE, 'offset': offset}
                items = response_list(await client.request(WB_STOCKS, body), 'data.items')
                rows = [wb_stock_row(item) for item in items]
                return rows, {'offset': offset+len(items)}, len(items) < WB_STOCKS_PAGE
            if kind == 'promos':
                if checkpoint.get('stage') != 'details':
                    start = datetime.combine(until, time.min, tzinfo=timezone.utc)
                    data = await client.request(WB_PROMOS, {'startDateTime': start.strftime('%Y-%m-%dT%H:%M:%SZ'),
                        'endDateTime': (start+timedelta(days=PROMOS_DAYS)).strftime('%Y-%m-%dT23:59:59Z'), 'allPromo': 'true', 'limit': 1000, 'offset': 0})
                    ids = sorted({p['id'] for p in response_list(data, 'data.promotions') if isinstance(p.get('id'), int)})
                    return [], {'stage': 'details', 'ids': ids, 'offset': 0}, not ids
                ids, offset = checkpoint['ids'], checkpoint.get('offset', 0)
                data = await client.request(WB_PROMO_DETAILS, {'promotionIDs': ids[offset:offset+PROMO_IDS]})
                rows = response_list(data, 'data.promotions')
                return rows, {'stage': 'details', 'ids': ids, 'offset': offset+PROMO_IDS}, offset+PROMO_IDS >= len(ids)
            if kind == 'funnel_days':
                if not 0 <= (until-since).days < 7:
                    raise ResponseError('invalid_funnel_day_period')
                ids, offset = checkpoint['ids'], checkpoint.get('offset', 0)
                batch = ids[offset:offset+WB_FUNNEL_BATCH]
                body = {'selectedPeriod': {'start': str(since), 'end': str(until)},
                        'nmIds': batch, 'skipDeletedNm': True, 'aggregationLevel': 'day'}
                rows = response_list(await client.request(WB_FUNNEL_DAYS, body))
                if any(not isinstance(row.get('product'), dict) or row['product'].get('nmId') not in batch for row in rows):
                    raise ResponseError('invalid_funnel_day_product')
                offset += len(batch)
                return rows, {**checkpoint, 'offset': offset}, offset >= len(ids)
            if kind == 'funnel':
                offset, end = checkpoint.get('offset', 0), until-timedelta(days=1)
                body = {'selectedPeriod': {'start': str(end-timedelta(days=6)), 'end': str(end)},
                        'pastPeriod': {'start': str(end-timedelta(days=13)), 'end': str(end-timedelta(days=7))},
                        'skipDeletedNm': True, 'orderBy': {'field': 'orderSum', 'mode': 'desc'}, 'limit': WB_STOCKS_PAGE, 'offset': offset}
                rows = response_list(await client.request(WB_FUNNEL, body), 'data.products')
                return rows, {'offset': offset+len(rows)}, len(rows) < WB_STOCKS_PAGE
            if kind == 'ads':
                if checkpoint.get('stage') != 'stats':
                    data = await client.request(WB_ADS_LIST, {})
                    groups = data.get('adverts') if isinstance(data, dict) else None
                    if groups is not None and not isinstance(groups, list): raise ResponseError('unexpected_response_schema')
                    start = str(since)
                    # A completed campaign spent nothing after its last change.
                    ids = sorted({a['advertId'] for g in groups or [] if g.get('status') in ADS_STATUSES for a in g.get('advert_list') or []
                                  if isinstance(a.get('advertId'), int) and (g['status'] != 7 or str(a.get('changeTime') or '')[:10] >= start)})
                    return [], {'stage': 'stats', 'ids': ids, 'offset': 0}, not ids
                ids, offset = checkpoint['ids'], checkpoint.get('offset', 0)
                data = await client.request(WB_ADS_STATS, {'ids': ','.join(map(str, ids[offset:offset+ADS_PAGE])), 'beginDate': str(since), 'endDate': str(until)})
                rows = [] if data is None else response_list(data)
                return rows, {'stage': 'stats', 'ids': ids, 'offset': offset+ADS_PAGE}, offset+ADS_PAGE >= len(ids)
            if kind == 'prices':
                offset = checkpoint.get('offset', 0)
                rows = response_list(await client.request(WB_PRICES, {'limit': PRICES_PAGE, 'offset': offset}), 'data.listGoods')
                return rows, {'offset': offset+len(rows)}, len(rows) < PRICES_PAGE
            if kind in ('reviews', 'questions'):
                # All unanswered feedbacks (questions) first, then answered
                # ones created since the window start.
                method, key, limit = (WB_FEEDBACKS, 'data.feedbacks', 199990) if kind == 'reviews' else (WB_QUESTIONS, 'data.questions', 10000)
                answered, skip = checkpoint.get('answered', False), checkpoint.get('skip', 0)
                # The basic token allows 5 feedback requests an hour for reviews and questions together:
                # answered pages are re-read only every few hours (the scheduler sets unanswered_only).
                only = {'unanswered_only': True} if checkpoint.get('unanswered_only') else {}
                params = {'isAnswered': 'true' if answered else 'false', 'take': WB_FEEDBACKS_PAGE, 'skip': skip, 'order': 'dateDesc'}
                if answered: params['dateFrom'] = int(datetime.combine(since, time.min, tzinfo=timezone.utc).timestamp())
                rows = response_list(await client.request(method, params), key)
                if len(rows) == WB_FEEDBACKS_PAGE:
                    if skip+2*WB_FEEDBACKS_PAGE > limit: raise ResponseError('review_page_limit')
                    return rows, {'answered': answered, 'skip': skip+len(rows), **only}, False
                if not answered and only: return rows, {'answered': False, 'skip': skip+len(rows), **only}, True
                if not answered: return rows, {'answered': True, 'skip': 0}, False
                return rows, {'answered': True, 'skip': skip+len(rows)}, True
            if kind == 'finance':
                cursor = checkpoint.get('rrdId', 0)
                rows = response_list(await client.request(WB_FINANCE, {'dateFrom': str(since), 'dateTo': str(until),
                    'period': 'daily', 'limit': WB_FINANCE_PAGE, 'rrdId': cursor}))
                # A short page is the last one; asking again would only return
                # 204 and spend another 12-hour basic-token slot.
                if not rows: return rows, checkpoint, True
                if len(rows) < WB_FINANCE_PAGE: return rows, {**checkpoint, 'fetched': True}, True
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
        # Full catalog enumeration. Ozon's visibility ALL leaves out archived
        # cards, whose past sales still need a product, so ARCHIVED is listed
        # after it. Each info request is a separate durable step.
        visibility = checkpoint.get('visibility', 'ALL')
        after = {'visibility': 'ARCHIVED', 'last_id': ''} if visibility == 'ALL' else {'stage': 'attributes', 'last_id': ''}
        if checkpoint.get('stage') == 'info':
            data = await client.request(OZON_PRODUCTS, {'product_id': checkpoint['product_ids']})
            rows = response_list(data, 'items')
            # After the last listing page: archived cards, then the card content.
            if checkpoint['done']: return rows, after, False
            return rows, {'last_id': checkpoint['next_id'], 'visibility': visibility}, False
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
        data = await client.request(OZON_LIST, {'filter': {'visibility': visibility}, 'last_id': cursor, 'limit': 1000})
        rows = response_list(data, 'result.items')
        result = data['result']
        # Ozon returns a last_id on the last page too: the listing ends with an
        # empty page, and the card content follows.
        if not rows: return [], after, False
        product_ids = [str(row['product_id']) for row in rows if row.get('product_id')]
        if len(product_ids) != len(rows): raise ResponseError('missing_product_id')
        next_id = result.get('last_id', '')
        if next_id and next_id == cursor: raise ResponseError('pagination_cursor_did_not_advance')
        return [], {'stage': 'info', 'product_ids': product_ids, 'next_id': next_id, 'done': not next_id, 'visibility': visibility}, False
    finally:
        if owned: await client.close()
