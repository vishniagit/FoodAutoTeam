"""Yandex Market Partner API, read-only, with durable cursors.

One business account contains FBS and FBY campaigns. Catalog identifiers are
seller offerId values, never Market card IDs. No customer identity is retained.
See docs/runbooks/yandex-market.txt for API contracts and accounting boundaries.
"""
import io
import json
import os
import re
import zipfile
from datetime import date
from urllib.parse import urlsplit

import httpx

from .http import LocalLimiter, Method, ResponseError, SafeHTTPClient

BASE = 'https://api.partner.market.yandex.ru'
KINDS = ('catalog', 'orders', 'stocks', 'prices', 'sales', 'finance', 'funnel', 'payments', 'ads', 'promos', 'reviews', 'questions')
REPORT_KINDS = ('sales', 'finance', 'funnel', 'payments', 'ads')
NEW_KINDS = ('funnel','payments','ads','promos','reviews','questions')
CAMPAIGNS = Method('ym.campaigns', 'GET', '/v2/campaigns', 'connection')
TOKEN = Method('ym.token', 'POST', '/v2/auth/token', 'connection')
PAGE = 50
MAX_REPORT_BYTES = 20_000_000
MAX_UNPACKED_BYTES = 100_000_000


def credentials():
    return os.getenv('YANDEX_API_TOKEN', '').strip()


def business_id():
    value = os.getenv('YANDEX_BUSINESS_ID', '').strip()
    if not value.isascii() or not value.isdigit() or int(value) <= 0:
        raise ResponseError('yandex_business_id_missing')
    return int(value)


def configured():
    try: return bool(credentials() and business_id())
    except ResponseError: return False


def client_for(*, transport=None):
    if not credentials(): raise ResponseError('credentials_missing')
    async def metadata(_event): pass
    return SafeHTTPClient(account_key='ym', base_url=BASE,
        headers={'Api-Key': credentials(), 'Accept': 'application/json'},
        limiter=LocalLimiter(0), metadata_hook=metadata, transport=transport, attempts=1)


def rows(value):
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ResponseError('unexpected_yandex_schema')
    return value


def result(data):
    if not isinstance(data, dict) or data.get('status') not in (None, 'OK'):
        raise ResponseError('yandex_rejected_request')
    value = data.get('result', data)
    if not isinstance(value, dict): raise ResponseError('unexpected_yandex_schema')
    return value


def positive(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ResponseError('invalid_yandex_identity')
    return value


def cursor(data, current):
    paging = data.get('paging', {})
    if not isinstance(paging, dict): raise ResponseError('invalid_yandex_paging')
    value = paging.get('nextPageToken', '')
    if not isinstance(value, str) or len(value) > 4000 or value and value == current:
        raise ResponseError('pagination_cursor_did_not_advance')
    return value


def method(kind, path, verb='POST'):
    return Method('ym.'+kind, verb, path, kind)


def campaigns_from(data):
    selected = []
    wanted = os.getenv('YANDEX_CAMPAIGN_IDS', '').strip()
    if wanted and not re.fullmatch(r'[0-9]+(?:\s*,\s*[0-9]+)*', wanted):
        raise ResponseError('invalid_yandex_campaign_ids')
    allow = {int(value) for value in wanted.split(',')} if wanted else set()
    for item in rows(data):
        if not isinstance(item.get('business'), dict): raise ResponseError('unexpected_yandex_schema')
        if item['business'].get('id') != business_id(): continue
        identity = positive(item.get('id'))
        if allow and identity not in allow: continue
        if item.get('apiAvailability') != 'AVAILABLE': raise ResponseError('yandex_campaign_api_unavailable')
        model = item.get('placementType')
        if model not in ('FBS', 'FBY'): raise ResponseError('yandex_placement_not_supported')
        selected.append({'id': identity, 'model': model, 'name': str(item.get('domain') or identity)[:200]})
    if not selected or allow and allow != {item['id'] for item in selected}:
        raise ResponseError('yandex_campaign_access')
    return sorted(selected, key=lambda item: item['id'])


async def verify_connection(*, client=None):
    owned = client is None
    client = client or client_for()
    try:
        key = result(await client.request(TOKEN, {})).get('apiKey')
        if not isinstance(key, dict) or not isinstance(key.get('authScopes'), list) or any(not isinstance(scope, str) for scope in key['authScopes']):
            raise ResponseError('unexpected_yandex_schema')
        scopes = key['authScopes']
        collected, token = [], ''
        for _ in range(20):
            data = result(await client.request(CAMPAIGNS, {'limit': 100, **({'pageToken': token} if token else {})}))
            collected.extend(rows(data.get('campaigns')))
            token = cursor(data, token)
            if not token: break
        else: raise ResponseError('pagination_limit_exceeded')
        return {'business_id': business_id(), 'campaigns': campaigns_from(collected), 'scopes': scopes}
    finally:
        if owned: await client.close()


async def bootstrap(client, checkpoint):
    """Each discovery page is committed before the next external request."""
    current = checkpoint.get('connection_cursor', '')
    data = result(await client.request(CAMPAIGNS, {'limit': 100, **({'pageToken': current} if current else {})}))
    collected = checkpoint.get('connection_campaigns', []) + rows(data.get('campaigns'))
    next_token = cursor(data, current)
    if next_token:
        return [], {'connection_cursor': next_token, 'connection_campaigns': collected}, False
    return [], {'business_id': business_id(), 'campaigns': campaigns_from(collected), 'cursor': ''}, False


def safe_order(raw):
    """Allowlist business fields: addresses, buyer names/phones never enter pages."""
    keep = ('orderId', 'campaignId', 'programType', 'status', 'substatus', 'creationDate', 'updateDate', 'fake', 'currency')
    items = [{key: item[key] for key in ('id', 'offerId', 'offerName', 'count', 'prices') if key in item}
             for item in rows(raw.get('items'))]
    return {**{key: raw[key] for key in keep if key in raw}, 'items': items}


async def fetch(kind, since, until, checkpoint, *, client=None):
    owned = client is None
    client = client or client_for()
    try:
        if 'business_id' not in checkpoint: return await bootstrap(client, checkpoint)
        if checkpoint['business_id'] != business_id(): raise ResponseError('yandex_business_changed')
        if kind in NEW_KINDS and not checkpoint.get('scope_verified'):
            key = result(await client.request(TOKEN, {})).get('apiKey')
            if not isinstance(key, dict) or not isinstance(key.get('authScopes'), list): raise ResponseError('unexpected_yandex_schema')
            scopes = {str(s).upper().replace(':', '_').replace('-', '_') for s in key['authScopes']}
            accepted = {'ALL_METHODS','ALL_METHODS_READ_ONLY'}
            if kind in ('reviews','questions'): accepted.add('COMMUNICATION')
            elif kind == 'payments': accepted.add('FINANCE_AND_ACCOUNTING')
            else:
                accepted.update(('PROMOTION','PROMOTION_READ_ONLY','FINANCE_AND_ACCOUNTING'))
                if kind == 'promos': accepted.update(('PRICING','PRICING_READ_ONLY'))
            if not scopes & accepted: raise ResponseError('yandex_scope_missing')
            return [], {**checkpoint, 'scope_verified': True}, False
        business = business_id()
        campaigns = checkpoint['campaigns']
        token = checkpoint.get('cursor', '')
        params = {'limit': PAGE, **({'pageToken': token} if token else {})}
        if kind == 'prices' and checkpoint.get('stage') == 'recommendations':
            data = result(await client.request(method('recommendations', f'/v2/businesses/{business}/offers/recommendations'), {}, params=params))
            values = [{'_sheet':'price_recommendation','value':item} for item in rows(data.get('offerRecommendations'))]
        elif kind in ('catalog', 'prices'):
            resource = 'offer-mappings' if kind == 'catalog' else 'offer-prices'
            data = result(await client.request(method(kind, f'/v2/businesses/{business}/{resource}'), {}, params=params))
            values = rows(data.get('offerMappings' if kind == 'catalog' else 'offers'))
        elif kind == 'orders':
            data = result(await client.request(method(kind, f'/v1/businesses/{business}/orders'),
                {'campaignIds': [item['id'] for item in campaigns], 'fake': False,
                 'dates': {'creationDateFrom': str(since), 'creationDateTo': str(until)}}, params=params))
            values = [safe_order(item) for item in rows(data.get('orders'))]
            if any(item.get('campaignId') not in {campaign['id'] for campaign in campaigns} for item in values):
                raise ResponseError('yandex_campaign_access')
        elif kind == 'stocks':
            return await stocks(client, checkpoint, params)
        elif kind in REPORT_KINDS:
            from .yandex_reports import fetch_report
            return await fetch_report(client, kind, since, until, checkpoint)
        elif kind in ('promos', 'reviews', 'questions'):
            from .yandex_communication import fetch
            return await fetch(client, kind, since, until, checkpoint, params)
        else: raise ResponseError('contract_not_verified')
        next_token = cursor(data, token)
        if kind == 'prices' and not next_token and checkpoint.get('stage') != 'recommendations':
            return values, {**checkpoint, 'cursor':'', 'stage':'recommendations'}, False
        return values, {**checkpoint, 'cursor': next_token}, not next_token
    finally:
        if owned: await client.close()


async def stocks(client, checkpoint, params):
    index = checkpoint.get('campaign_index', 0)
    # FBS stocks are a business-wide snapshot, even with several shops.
    campaigns, fbs_seen = [], False
    for item in checkpoint['campaigns']:
        if item['model'] == 'FBS':
            if fbs_seen: continue
            fbs_seen = True
        campaigns.append(item)
    campaign = campaigns[index]
    model, identity = campaign['model'], campaign['id']
    token = checkpoint.get('cursor', '')
    if model == 'FBS' and 'warehouses' not in checkpoint:
        data = result(await client.request(method('warehouses', f'/v3/businesses/{business_id()}/warehouses'), {},
            params={'limit': 30, **({'pageToken': checkpoint['warehouse_cursor']} if checkpoint.get('warehouse_cursor') else {})}))
        found = checkpoint.get('warehouse_list', []) + [positive(item.get('id')) for item in rows(data.get('warehouses'))]
        next_token = cursor(data, checkpoint.get('warehouse_cursor', ''))
        if next_token: return [], {**checkpoint, 'warehouse_list': found, 'warehouse_cursor': next_token}, False
        if not found: raise ResponseError('yandex_warehouses_missing')
        return [], {**checkpoint, 'warehouses': sorted(set(found)), 'warehouse_index': 0}, False
    if model == 'FBS':
        warehouse = checkpoint['warehouses'][checkpoint.get('warehouse_index', 0)]
        data = result(await client.request(method('stocks', f'/v3/businesses/{business_id()}/offers/stocks'),
            {'partnerWarehouseId': warehouse}, params=params))
        values = [{**item, '_warehouse_id': str(warehouse), '_model': model, '_campaign_id': identity}
                  for item in rows(data.get('offers'))]
    else:
        data = result(await client.request(method('stocks', f'/v2/campaigns/{identity}/offers/stocks'), {'withTurnover': True}, params=params))
        values = [{**item, '_warehouse_id': str(positive(warehouse.get('warehouseId'))), '_model': model, '_campaign_id': identity}
                  for warehouse in rows(data.get('warehouses')) for item in rows(warehouse.get('offers'))]
    next_token = cursor(data, token)
    next_page = {**checkpoint, 'cursor': next_token}
    if next_token: return values, next_page, False
    if model == 'FBS' and checkpoint.get('warehouse_index', 0)+1 < len(checkpoint['warehouses']):
        return values, {**next_page, 'warehouse_index': checkpoint.get('warehouse_index', 0)+1}, False
    if index+1 < len(campaigns):
        return values, {**next_page, 'campaign_index': index+1}, False
    return values, next_page, True


async def download_report(url, *, transport=None):
    """Signed downloads use a separate client without the Partner API key."""
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.hostname not in ('storage.yandexcloud.net', 'market-mbi-prod.s3-private.mds.yandex.net') or parts.port not in (None, 443) or parts.username or parts.password:
        raise ResponseError('invalid_yandex_report_url')
    try:
        async with httpx.AsyncClient(timeout=45, follow_redirects=False, transport=transport) as client:
            async with client.stream('GET', url) as response:
                if response.status_code != 200: raise ResponseError('yandex_report_download_failed')
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    content.extend(chunk)
                    if len(content) > MAX_REPORT_BYTES: raise ResponseError('report_size_limit')
    except httpx.TransportError: raise ResponseError('yandex_report_download_failed') from None
    return unpack_report(bytes(content))


def unpack_report(content):
    try:
        if len(content) > MAX_REPORT_BYTES: raise ValueError()
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            members = archive.infolist()
            if len(members) > 100 or sum(member.file_size for member in members) > MAX_UNPACKED_BYTES: raise ValueError()
            tables = {}
            for member in members:
                if member.is_dir(): continue
                if not member.filename.endswith('.json') or member.flag_bits & 1: raise ValueError()
                # No extraction to disk; sheet names are metadata, never paths.
                table = json.loads(archive.read(member).decode('utf-8-sig'))
                if isinstance(table, dict): table = table.get('rows')
                if not isinstance(table, list): raise ValueError()
                name = member.filename.rsplit('/', 1)[-1][:-5]
                if name in tables: raise ValueError()
                tables[name] = rows(table)
            return tables
    except (ValueError, KeyError, OSError, zipfile.BadZipFile, RuntimeError):
        raise ResponseError('invalid_yandex_report') from None
