"""Read-only WB Promotion/Jam and Ozon Performance contracts for MS3."""
import os
from datetime import timedelta

from .http import AuthError, LocalLimiter, Method, ResponseError, SafeHTTPClient
from .marketplace_sales import metadata

WB_ADVERT = 'https://advert-api.wildberries.ru'
WB_ANALYTICS = 'https://seller-analytics-api.wildberries.ru'
OZON_PERFORMANCE = 'https://api-performance.ozon.ru'
ZONES = Method('wb.ads_zones', 'GET', '/api/advert/v4/fullstats', 'ads_zones')
CLUSTERS = Method('wb.ads_clusters', 'POST', '/adv/v1/normquery/stats', 'ads_clusters')
CLUSTER_LIST = Method('wb.ads_cluster_list', 'POST', '/adv/v0/normquery/list', 'ads_cluster_list')
GET_MINUS = Method('wb.ads_cluster_minus', 'POST', '/adv/v0/normquery/get-minus', 'ads_cluster_list')
BIDS = Method('wb.ads_cluster_bids', 'POST', '/adv/v0/normquery/get-bids', 'ads_cluster_bids')
SEARCH = Method('wb.search_queries', 'POST', '/api/v2/search-report/product/search-texts', 'search_queries')
SEARCH_DAYS = Method('wb.search_query_orders', 'POST', '/api/v2/search-report/product/orders', 'search_queries')
TOKEN = Method('ozon.performance_token', 'POST', '/api/client/token', 'performance')
DAILY = Method('ozon.ads_daily', 'GET', '/api/client/statistics/daily/json', 'performance')
PRODUCTS = Method('ozon.ads_products', 'POST', '/api/client/statistics/products/sku', 'performance')
CAMPAIGNS = Method('ozon.ads_campaigns', 'GET', '/api/client/campaign', 'performance')

CONTRACTS = {
    ('wb', 'ads_zones'): (WB_ADVERT, ZONES, 3601),
    ('wb', 'ads_clusters'): (WB_ADVERT, CLUSTERS, 1801),
    ('wb', 'ads_cluster_list'): (WB_ADVERT, CLUSTER_LIST, 721),
    ('wb', 'ads_cluster_bids'): (WB_ADVERT, BIDS, 721),
    ('wb', 'search_queries'): (WB_ANALYTICS, SEARCH, 3601),
    ('ozon', 'ozon_ads_daily'): (OZON_PERFORMANCE, DAILY, 2),
    ('ozon', 'ozon_ads_products'): (OZON_PERFORMANCE, PRODUCTS, 2),
    ('ozon', 'ozon_ads_campaigns'): (OZON_PERFORMANCE, CAMPAIGNS, 2),
}
INTERVALS = dict(ads_zones=1440, ads_clusters=1440, ads_cluster_list=360, ads_cluster_bids=360,
                 search_queries=61, ozon_ads_daily=720, ozon_ads_products=360, ozon_ads_campaigns=360)
LABELS = dict(ads_zones='Реклама WB по зонам', ads_clusters='Кластеры рекламы WB',
              ads_cluster_list='Кластеры и минус-фразы WB', ads_cluster_bids='Ставки кластеров WB',
              search_queries='Поисковые запросы WB', ozon_ads_daily='Реклама Ozon по дням',
              ozon_ads_products='Реклама Ozon по SKU', ozon_ads_campaigns='Кампании Ozon Performance')
OZON_KINDS = {kind for provider, kind in CONTRACTS if provider == 'ozon'}
JAM_REQUIRED = 'Нужна подписка WB «Джем». Следующая попытка возможна через сутки.'
SEARCH_UNAVAILABLE = 'WB ограничил доступ к этому отчёту. Следующая попытка возможна через сутки.'
PERFORMANCE_MISSING = 'Ozon Performance не подключён.'
PAGE_SIZE = 50


def search_stream_error(kind, error):
    return SEARCH_UNAVAILABLE if kind == 'search_queries' and error == JAM_REQUIRED else error


def performance_credentials():
    return (os.getenv('OZON_PERFORMANCE_CLIENT_ID', '').strip(),
            os.getenv('OZON_PERFORMANCE_CLIENT_SECRET', '').strip())


async def performance_client():
    client_id, secret = performance_credentials()
    if not client_id or not secret:
        raise ResponseError('performance_credentials_missing')
    client = SafeHTTPClient(account_key='ozon-performance', base_url=OZON_PERFORMANCE, headers={},
                            limiter=LocalLimiter(0), metadata_hook=metadata, attempts=1)
    try:
        auth = await client.request(TOKEN, {'client_id': client_id, 'client_secret': secret, 'grant_type': 'client_credentials'})
        token = auth.get('access_token') if isinstance(auth, dict) else None
        if not isinstance(token, str) or not token:
            raise ResponseError('performance_auth_response_invalid')
        client.client.headers['Authorization'] = 'Bearer ' + token
    except BaseException:
        await client.close()
        raise
    return client


def rows_at(data, key=None):
    if key:
        for part in key.split('.'):
            data = data.get(part) if isinstance(data, dict) else None
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise ResponseError('unexpected_response_schema')
    return data


def search_page_rows(rows, sku, search_days=False):
    if search_days:
        return [{'grain': 'day', 'nmId': sku, 'text': item['text'], 'frequency': item.get('frequency'), **day}
                for item in rows for day in rows_at(item, 'dateItems') if 'text' in item]
    return [{**item, 'grain': 'period'} for item in rows]


async def fetch_search(since, until, checkpoint, client):
    nm_ids = checkpoint['ids']
    if not nm_ids:
        return [], checkpoint, True
    period = {'start': str(since), 'end': str(until)}
    try:
        result = rows_at(await client.request(SEARCH, {'nmIds': nm_ids, 'currentPeriod': period,
            'topOrderBy': 'orders', 'orderBy': {'field': 'orders', 'mode': 'desc'},
            'includeSearchTexts': True, 'includeSubstitutedSKUs': False, 'limit': 30}), 'data.items')
        rows = search_page_rows(result, None)
        focus = checkpoint.get('focus')
        texts = checkpoint.get('texts', [])
        if focus is not None:
            current = [item['text'] for item in result if str(item.get('nmId')) == str(focus)
                       and isinstance(item.get('text'), str) and item['text'].strip()]
            texts = list(dict.fromkeys(current or texts))[:30]
        if focus is not None and texts:
            daily = await client.request(SEARCH_DAYS, {'period': period, 'nmId': focus, 'searchTexts': texts})
            rows.extend(search_page_rows(rows_at(daily, 'data.items'), focus, search_days=True))
    except AuthError as error:
        if error.status == 403:
            raise AuthError('wb_jam_required', 403) from None
        raise
    return rows, {**checkpoint, 'order_sku': focus if focus is not None and texts else None, 'order_texts': texts}, True


def daily_rows(data):
    if isinstance(data, list):
        return rows_at(data)
    if isinstance(data, dict):
        for key in ('rows', 'data', 'items'):
            if key in data:
                return rows_at(data, key)
    raise ResponseError('unexpected_response_schema')


async def fetch(provider, kind, since, until, checkpoint, client):
    if kind == 'search_queries':
        return await fetch_search(since, until, checkpoint, client)
    if kind == 'ozon_ads_campaigns':
        page = checkpoint.get('page', 1)
        rows = rows_at(await client.request(CAMPAIGNS, {'page': page, 'pageSize': PAGE_SIZE}), 'list')
        return rows, {'page': page + 1}, len(rows) < PAGE_SIZE

    ids = checkpoint['ids']
    offset = checkpoint.get('offset', 0)
    limit = 100 if kind.startswith('ads_cluster') else PAGE_SIZE
    batch = ids[offset:offset + limit]
    cursor = {**checkpoint, 'offset': offset + len(batch)}
    done = cursor['offset'] >= len(ids)
    if not batch:
        return [], cursor, True
    if kind == 'ads_zones':
        # The spec declares advertIds as style=form, explode=false: one comma-separated value (repeated keys get 400).
        data = await client.request(ZONES, {'advertIds': ','.join(str(ad) for ad in batch), 'beginDate': str(since), 'endDate': str(until)})
        return rows_at(data, 'rows'), cursor, done
    if kind == 'ads_clusters':
        data = await client.request(CLUSTERS, {'from': str(since), 'to': str(until),
                                             'items': [{'advertId': ad, 'nmId': sku} for ad, sku in batch]})
        return rows_at(data, 'items'), cursor, done
    if kind in ('ads_cluster_list', 'ads_cluster_bids'):
        pairs = {'items': [{'advert_id': ad, 'nm_id': sku} for ad, sku in batch]}
        if kind == 'ads_cluster_bids':
            return rows_at(await client.request(BIDS, pairs), 'bids'), cursor, done
        listing = rows_at(await client.request(CLUSTER_LIST, {'items': [
            {'advertId': ad, 'nmId': sku} for ad, sku in batch]}), 'items')
        minus = rows_at(await client.request(GET_MINUS, pairs), 'items')
        return ([{'section': 'clusters', **row} for row in listing] +
                [{'section': 'minus', **row} for row in minus]), cursor, done
    bounds = {'dateFrom': str(since), 'dateTo': str(until)}
    if kind == 'ozon_ads_products':
        return rows_at(await client.request(PRODUCTS, {**bounds, 'campaignIds': batch}), 'rows'), cursor, done
    try:
        data = await client.request(DAILY, {**bounds, 'campaignIds': batch})
    except ResponseError as error:
        if error.status not in (400, 422):
            raise
        data = await client.request(DAILY, {**bounds, 'campaigns': batch})
    return daily_rows(data), cursor, done


def window(kind, end):
    days = {'ads_zones': 31, 'ads_clusters': 31, 'search_queries': 7, 'ozon_ads_daily': 7, 'ozon_ads_products': 2}
    return end - timedelta(days=days.get(kind, 1) - 1), end
