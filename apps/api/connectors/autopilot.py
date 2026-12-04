"""Fixed-host, single-attempt marketplace writes with read-back verification.

No write transport retry is permitted: a timeout may mean a successful change.
Activation is server-side, separate from the organization's business policy.
"""
import os
from decimal import Decimal
import httpx


class ExecutionError(Exception):
    def __init__(self, code, *, uncertain=False, retry_after=None, details=None):
        self.code, self.uncertain, self.retry_after = code, uncertain, retry_after
        self.details = details
        super().__init__(code)


def enabled(provider, kind, tenant):
    from ..services.marketplace_work import configured_tenant
    from ..services.mp_actions import live_writes_enabled
    wave = {'card_create', 'card_update', 'card_media', 'price', 'promo_join', 'promo_leave', 'review_reply', 'question_answer'}
    supported = {'wb': (wave - {'promo_leave'}) | {'ads', 'reply', 'content', 'ads_minus', 'ads_cluster_bid', 'ads_campaign_pause'},
                 'ozon': wave | {'ads', 'reply'}, 'ym': wave}
    credentials = bool(os.getenv('WB_API_TOKEN')) if provider == 'wb' else bool(
        os.getenv('OZON_PERFORMANCE_CLIENT_ID') and os.getenv('OZON_PERFORMANCE_CLIENT_SECRET')) if kind == 'ads' else bool(
        os.getenv('YANDEX_API_TOKEN') and os.getenv('YANDEX_BUSINESS_ID')) if provider == 'ym' else bool(
        os.getenv('OZON_CLIENT_ID') and os.getenv('OZON_API_KEY'))
    return (kind in supported.get(provider, set()) and credentials
            and live_writes_enabled()
            and tenant == configured_tenant()
            and kind in {value.strip() for value in os.getenv('AUTOPILOT_LIVE_KINDS', '').split(',')})


class MarketplaceExecutor:
    def __init__(self, provider, kind, tenant, *, transport=None, read_only=False):
        self.provider, self.kind = provider, kind
        self.tenant, self.injected_transport = tenant, transport is not None
        if transport is None and not read_only and not enabled(provider, kind, tenant):
            raise ExecutionError('live_executor_disabled')
        self.client = httpx.Client(timeout=httpx.Timeout(30, connect=5), follow_redirects=False,
                                   trust_env=False, transport=transport)
        self.token = None
        self.read_only = read_only

    def close(self):
        self.client.close()

    def request(self, method, host, path, payload=None, *, write=False):
        hosts = {'wb': {'https://content-api.wildberries.ru', 'https://discounts-prices-api.wildberries.ru',
                       'https://feedbacks-api.wildberries.ru', 'https://advert-api.wildberries.ru', 'https://dp-calendar-api.wildberries.ru'},
                 'ozon': {'https://api-seller.ozon.ru', 'https://api-performance.ozon.ru'},
                 'ym': {'https://api.partner.market.yandex.ru'}}
        if host not in hosts.get(self.provider, set()) or not path.startswith('/') or path.startswith('//') or any(c in path for c in ('?', '#', '://')):
            raise ExecutionError('invalid_marketplace_endpoint')
        if write and (self.read_only or not self.injected_transport and not enabled(self.provider, self.kind, self.tenant)):
            raise ExecutionError('live_executor_disabled')
        if self.provider == 'wb':
            token = os.getenv('WB_API_TOKEN', '')
            if not token:
                raise ExecutionError('credentials_missing')
            headers = {'Authorization': token}
        elif self.provider == 'ym':
            from .yandex_market import credentials
            if not credentials():
                raise ExecutionError('credentials_missing')
            headers = {'Api-Key': credentials()}
        elif host == 'https://api-performance.ozon.ru':
            if self.token is None:
                client_id, secret = os.getenv('OZON_PERFORMANCE_CLIENT_ID', ''), os.getenv('OZON_PERFORMANCE_CLIENT_SECRET', '')
                if not client_id or not secret:
                    raise ExecutionError('performance_credentials_missing')
                try:
                    response = self.client.post(host + '/api/client/token', json={
                        'client_id': client_id, 'client_secret': secret, 'grant_type': 'client_credentials'})
                    if response.status_code != 200:
                        raise ExecutionError('performance_auth_failed')
                    self.token = response.json()['access_token']
                except (httpx.HTTPError, ValueError, KeyError):
                    raise ExecutionError('performance_auth_failed') from None
            headers = {'Authorization': 'Bearer ' + self.token}
        else:
            identity, token = os.getenv('OZON_CLIENT_ID', ''), os.getenv('OZON_API_KEY', '')
            if not identity or not token:
                raise ExecutionError('credentials_missing')
            headers = {'Client-Id': identity, 'Api-Key': token}
        try:
            response = self.client.request(method, host + path, headers=headers,
                params=payload if method == 'GET' else None, json=payload if method != 'GET' else None)
        except httpx.HTTPError:
            raise ExecutionError('source_timeout', uncertain=write) from None
        if response.status_code == 429 or self.provider == 'ym' and response.status_code == 420:
            try:
                seconds = max(1, min(86400, int(response.headers.get('X-Ratelimit-Retry') or response.headers.get('Retry-After') or '60')))
            except ValueError:
                seconds = 60
            raise ExecutionError('source_rate_limited', retry_after=seconds)
        if response.status_code in (401, 403):
            raise ExecutionError('source_access_denied')
        if response.status_code >= 500:
            raise ExecutionError('source_unavailable', uncertain=write)
        if not 200 <= response.status_code < 300:
            try:
                raw = response.json()
                details = {k: raw[k] for k in ('code', 'message', 'errorText', 'errors') if k in raw} if isinstance(raw, dict) else None
            except ValueError:
                details = None
            raise ExecutionError('source_rejected', details=details)
        if response.status_code == 204:
            return {}
        try:
            data = response.json()
        except ValueError:
            raise ExecutionError('source_contract_mismatch', uncertain=write) from None
        if not isinstance(data, (dict, list)):
            raise ExecutionError('source_contract_mismatch', uncertain=write)
        return data

    def price(self, payload):
        if self.provider == 'wb':
            data = self.request('GET', 'https://discounts-prices-api.wildberries.ru', '/api/v2/list/goods/filter',
                {'limit': 100, 'offset': 0, 'filterNmID': payload['external_sku']})
            goods = (data.get('data') or {}).get('listGoods') or []
            row = next((g for g in goods if str(g.get('nmID')) == payload['external_sku']), None)
            sizes = row.get('sizes') or [] if row else []
            if not row or not sizes or len({str(s.get('price')) for s in sizes}) != 1:
                raise ExecutionError('source_contract_mismatch')
            return {'price': str(sizes[0]['price']), 'discount': str(row.get('discount', 0))}
        data = self.request('POST', 'https://api-seller.ozon.ru', '/v5/product/info/prices',
            {'filter': {'offer_id': [payload['offer_id']], 'visibility': 'ALL'}, 'limit': 100})
        rows = data.get('items') or []
        row = next((r for r in rows if r.get('offer_id') == payload['offer_id']), None)
        if not row or not isinstance(row.get('price'), dict) or 'price' not in row['price']:
            raise ExecutionError('source_contract_mismatch')
        raw = row['price']
        # Never overwrite an active discounted promotion with a base-price rule.
        seller = raw.get('marketing_seller_price') or raw['price']
        return {'price': str(raw['price']), 'seller_price': str(seller)}

    def reply(self, payload):
        if self.provider == 'wb':
            data = self.request('GET', 'https://feedbacks-api.wildberries.ru', '/api/v1/feedback', {'id': payload['source_id']})
            raw = data.get('data') or {}
            row = raw.get('feedback') or raw
            if not isinstance(row, dict) or str(row.get('id')) != payload['source_id']:
                raise ExecutionError('source_contract_mismatch')
            source_text = '\n'.join(part for part in (row.get('text') or '',
                'Достоинства: '+row['pros'] if row.get('pros') else '',
                'Недостатки: '+row['cons'] if row.get('cons') else '') if part)[:4000] or 'Без текста'
            return {'text': (row.get('answer') or {}).get('text') or '', 'rating': row.get('productValuation'),
                    'source_text': source_text, 'card': row}
        data = self.request('POST', 'https://api-seller.ozon.ru', '/v1/review/comment/list',
            {'review_id': payload['source_id'], 'limit': 100, 'sort_dir': 'DESC'})
        comments = data.get('comments')
        if not isinstance(comments, list) or data.get('has_next'):
            raise ExecutionError('source_contract_mismatch')
        texts = [c.get('text') for c in comments if c.get('is_owner') is True]
        return {'text': texts[0] if texts else ''}

    def ads(self, payload):
        if self.provider == 'wb':
            data = self.request('GET', 'https://advert-api.wildberries.ru', '/api/advert/v2/adverts', {'ids': payload['campaign_id']})
            rows = data.get('adverts') or []
            row = next((r for r in rows if str(r.get('id')) == payload['campaign_id']), None)
            if not row or row.get('status') not in (9, 11):
                raise ExecutionError('source_contract_mismatch')
            return {'paused': row['status'] == 11}
        data = self.request('GET', 'https://api-performance.ozon.ru', '/api/client/campaign', {'campaignIds': payload['campaign_id']})
        row = next((r for r in data.get('list', []) if str(r.get('id')) == payload['campaign_id']), None)
        if not row or row.get('state') not in ('CAMPAIGN_STATE_RUNNING', 'CAMPAIGN_STATE_STOPPED', 'CAMPAIGN_STATE_INACTIVE'):
            raise ExecutionError('source_contract_mismatch')
        return {'paused': row['state'] != 'CAMPAIGN_STATE_RUNNING'}

    def content(self, payload):
        if self.provider != 'wb':
            raise ExecutionError('content_contract_requires_validation')
        data = self.request('POST', 'https://content-api.wildberries.ru', '/content/v2/get/cards/list',
            {'settings': {'cursor': {'limit': 100}, 'filter': {'textSearch': payload['external_sku'], 'withPhoto': -1}}})
        row = next((r for r in data.get('cards', []) if str(r.get('nmID')) == payload['external_sku']), None)
        required = {'nmID', 'vendorCode', 'sizes', 'dimensions', 'characteristics'}
        if not row or not required <= set(row):
            raise ExecutionError('source_contract_mismatch')
        return {'title': row.get('title', ''), 'description': row.get('description', ''), 'card': row}

    def read(self, payload):
        return getattr(self, self.kind)(payload)

    def matches(self, payload, state):
        if self.kind == 'price':
            return Decimal(state['price']) == Decimal(payload['price']) and (
                self.provider != 'wb' or Decimal(state['discount']) == Decimal(payload['discount']))
        if self.kind == 'reply':
            return state['text'].strip() == payload['text'].strip()
        if self.kind == 'ads':
            return state['paused']
        return state['title'] == payload['title'] and state['description'] == payload['description']

    def preflight(self, payload):
        state = self.read(payload)
        if self.matches(payload, state):
            return state, True
        if self.kind == 'price':
            if Decimal(state['price']) != Decimal(payload['before']):
                raise ExecutionError('external_state_changed')
            if self.provider == 'wb' and Decimal(state['discount']) != Decimal(payload['discount']):
                raise ExecutionError('external_state_changed')
            if self.provider == 'ozon' and Decimal(state['seller_price']) != Decimal(state['price']):
                raise ExecutionError('promotion_controls_price')
        if self.kind == 'reply' and state['text']:
            raise ExecutionError('review_already_answered')
        if self.kind == 'reply' and self.provider == 'wb':
            from ..services.marketplace_work import digest
            if state.get('rating') != payload.get('rating') or digest({'text': state.get('source_text')}) != payload.get('text_hash'):
                raise ExecutionError('external_review_changed')
        return state, False

    def submit(self, payload, before):
        if self.read_only:
            raise ExecutionError('executor_read_only')
        if self.kind == 'price' and self.provider == 'wb':
            data = self.request('POST', 'https://discounts-prices-api.wildberries.ru', '/api/v2/upload/task',
                {'data': [{'nmID': int(payload['external_sku']), 'price': int(Decimal(payload['price'])),
                           'discount': int(Decimal(payload['discount']))}]}, write=True)
            identity = (data.get('data') or {}).get('id')
            if data.get('error') or identity is None:
                raise ExecutionError('source_contract_mismatch', uncertain=True)
            return str(identity)
        if self.kind == 'price':
            data = self.request('POST', 'https://api-seller.ozon.ru', '/v1/product/import/prices',
                {'prices': [{'offer_id': payload['offer_id'], 'price': payload['price'], 'currency_code': 'RUB'}]}, write=True)
            rows = data.get('result') or []
            if len(rows) != 1 or rows[0].get('offer_id') != payload['offer_id']:
                raise ExecutionError('source_contract_mismatch', uncertain=True)
            if rows[0].get('errors') or not rows[0].get('updated'):
                raise ExecutionError('source_rejected')
            return None
        if self.kind == 'reply' and self.provider == 'wb':
            data = self.request('PATCH', 'https://feedbacks-api.wildberries.ru', '/api/v1/feedbacks/answer',
                {'id': payload['source_id'], 'text': payload['text']}, write=True)
            if data.get('error'):
                raise ExecutionError('source_rejected')
            return None
        if self.kind == 'reply':
            data = self.request('POST', 'https://api-seller.ozon.ru', '/v1/review/comment/create',
                {'review_id': payload['source_id'], 'text': payload['text'], 'mark_review_as_processed': True}, write=True)
            if not data.get('comment_id'):
                raise ExecutionError('source_contract_mismatch', uncertain=True)
            return str(data['comment_id'])
        if self.kind == 'ads':
            if self.provider == 'wb':
                self.request('GET', 'https://advert-api.wildberries.ru', '/adv/v0/pause', {'id': payload['campaign_id']}, write=True)
            else:
                identity = payload['campaign_id']
                if not identity.isascii() or not identity.isdigit():
                    raise ExecutionError('invalid_campaign_id')
                self.request('POST', 'https://api-performance.ozon.ru', '/api/client/campaign/' + identity + '/deactivate', {}, write=True)
            return None
        if self.kind == 'content':
            card = {k: v for k, v in before['card'].items() if k in ('nmID', 'vendorCode', 'brand', 'title', 'description', 'dimensions', 'characteristics', 'sizes')}
            card.update(title=payload['title'], description=payload['description'])
            data = self.request('POST', 'https://content-api.wildberries.ru', '/content/v2/cards/update', [card], write=True)
            if data.get('error'):
                raise ExecutionError('source_rejected')
            return None
        raise ExecutionError('executor_unavailable')
