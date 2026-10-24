"""Read-only marketplace sales sources; credentials never leave the server."""
import os
from datetime import timedelta

from .http import LocalLimiter, Method, ResponseError, SafeHTTPClient

WB_SALES = Method('wb.sales', 'GET', '/api/v1/supplier/sales', 'sales')
OZON_ACCRUALS = Method('ozon.accruals', 'POST', '/v1/finance/accrual/by-day', 'accruals')
WB_LIMITER = LocalLimiter(interval=61)
OZON_LIMITER = LocalLimiter(interval=0.3)


async def metadata(_event):
    # Transport errors expose only a category/status, never headers or responses.
    pass


def wb_token(kind=None):
    """A same-seller Finance key can be rotated without changing other streams.

    An explicitly configured finance key is authoritative: never fall back to a
    different token after WB rejects it. Secrets are consumed only server-side.
    """
    if kind == 'finance':
        finance = os.getenv('WB_FINANCE_API_TOKEN', '').strip()
        if finance:
            return finance
    return os.getenv('WB_API_TOKEN', '').strip()


def configured(provider):
    if provider == 'ym':
        from .yandex_market import configured as yandex_configured
        return yandex_configured()
    if provider not in ('wb', 'ozon'): return False
    names = ('WB_API_TOKEN',) if provider == 'wb' else ('OZON_CLIENT_ID', 'OZON_API_KEY')
    return all(os.getenv(name, '').strip() for name in names)


def source(provider, *, transport=None):
    if provider not in ('wb', 'ozon'): raise ResponseError('contract_not_verified')
    if not configured(provider):
        raise ResponseError('credentials_missing')
    if provider == 'wb':
        base = 'https://statistics-api.wildberries.ru'
        headers = {'Authorization': os.environ['WB_API_TOKEN']}
        limiter = WB_LIMITER
    else:
        base = 'https://api-seller.ozon.ru'
        headers = {'Client-Id': os.environ['OZON_CLIENT_ID'], 'Api-Key': os.environ['OZON_API_KEY']}
        limiter = OZON_LIMITER
    return SafeHTTPClient(account_key=provider, base_url=base, headers=headers,
                          limiter=limiter, metadata_hook=metadata, transport=transport, attempts=1)


async def sales_pages(provider, since, until, progress, *, client=None):
    owned = client is None
    client = client or source(provider)
    try:
        if provider == 'wb':
            cursor = since.isoformat() + 'T00:00:00'
            for _ in range(200):
                data = await client.request(WB_SALES, {'dateFrom': cursor, 'flag': 0})
                if not isinstance(data, list):
                    raise ResponseError('unexpected_response_schema')
                yield data
                await progress('Загружена страница продаж WB')
                # WB documents an approximate 80,000-row page. Continue until
                # an empty page: a shorter page is not proof of completeness.
                if not data:
                    return
                changed = [row.get('lastChangeDate') for row in data]
                if any(not isinstance(value, str) or not value for value in changed):
                    raise ResponseError('missing_pagination_cursor')
                next_cursor = max(changed)
                if next_cursor <= cursor:
                    # Inclusive boundary can return the last record again.
                    if len(data) < 80000 and all(value == cursor for value in changed):
                        return
                    raise ResponseError('pagination_cursor_did_not_advance')
                cursor = next_cursor
            raise ResponseError('pagination_limit_exceeded')
        else:
            day = since
            while day <= until:
                cursor = ''
                seen = set()
                for _ in range(200):
                    data = await client.request(OZON_ACCRUALS, {'date': day.isoformat(), 'last_id': cursor})
                    if not isinstance(data, dict) or not isinstance(data.get('accruals'), list):
                        raise ResponseError('unexpected_response_schema')
                    yield data['accruals']
                    await progress('Ozon: ' + day.isoformat())
                    next_cursor = data.get('last_id')
                    if next_cursor in (None, ''):
                        break
                    if not isinstance(next_cursor, str) or next_cursor in seen:
                        raise ResponseError('pagination_cursor_did_not_advance')
                    seen.add(next_cursor)
                    cursor = next_cursor
                else:
                    raise ResponseError('pagination_limit_exceeded')
                day += timedelta(days=1)
    finally:
        if owned:
            await client.close()

OZON_PRODUCTS = Method('ozon.products', 'POST', '/v3/product/info/list', 'products')
WB_CARDS = Method('wb.cards', 'POST', '/content/v2/get/cards/list', 'cards')
CARDS_LIMITER = LocalLimiter(interval=0.7)


async def product_names(provider, skus, *, client=None):
    """Read actual card titles, mapping only identifiers from this account."""
    wanted = {str(sku) for sku in skus}
    if not wanted:
        return {}
    owned = client is None
    if client is None:
        if provider == 'ozon':
            client = source(provider)
        else:
            if not configured('wb'):
                raise ResponseError('credentials_missing')
            client = SafeHTTPClient(account_key='wb', base_url='https://content-api.wildberries.ru',
                                    headers={'Authorization': os.environ['WB_API_TOKEN']},
                                    limiter=CARDS_LIMITER, metadata_hook=metadata, attempts=1)
    result = {}
    try:
        if provider == 'ozon':
            identifiers = sorted(wanted)
            for offset in range(0, len(identifiers), 1000):
                data = await client.request(OZON_PRODUCTS, {'sku': identifiers[offset:offset+1000]})
                if not isinstance(data, dict) or not isinstance(data.get('items'), list):
                    raise ResponseError('unexpected_product_schema')
                for card in data['items']:
                    title = card.get('name')
                    if not isinstance(title, str) or not title.strip():
                        continue
                    identities = [card.get('sku')]
                    identities.extend(source.get('sku') for source in card.get('sources', []) if isinstance(source, dict))
                    for sku in identities:
                        if str(sku) in wanted:
                            result[str(sku)] = {'name': title.strip(), 'article': str(card.get('offer_id') or '')}
        else:
            cursor = {'limit': 100}
            seen = set()
            for _ in range(50):
                data = await client.request(WB_CARDS, {'settings': {'sort': {'ascending': False},
                                             'cursor': cursor, 'filter': {'withPhoto': -1}}})
                if not isinstance(data, dict) or not isinstance(data.get('cards'), list):
                    raise ResponseError('unexpected_product_schema')
                for card in data['cards']:
                    sku, title = str(card.get('nmID')), card.get('title')
                    if sku in wanted and isinstance(title, str) and title.strip():
                        result[sku] = {'name': title.strip(), 'article': str(card.get('vendorCode') or '')}
                if wanted <= result.keys():
                    break
                page_cursor = data.get('cursor') or {}
                if not data['cards'] or page_cursor.get('total', 0) < 100:
                    break
                key = (page_cursor.get('updatedAt'), page_cursor.get('nmID'))
                if not all(key) or key in seen:
                    raise ResponseError('pagination_cursor_did_not_advance')
                seen.add(key)
                cursor = {'limit': 100, 'updatedAt': key[0], 'nmID': key[1]}
        return result
    finally:
        if owned:
            await client.close()
