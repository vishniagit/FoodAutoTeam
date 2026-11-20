"""First-wave contracts. No I/O in validate/build_request; one request per worker step.

Official references live beside each fixed endpoint. Unavailable operations fail
closed, including WB promo removal. Transport is always MarketplaceExecutor.
"""
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit
from .autopilot import ExecutionError

WB = 'https://content-api.wildberries.ru'
OZ = 'https://api-seller.ozon.ru'
YM = 'https://api.partner.market.yandex.ru'
WB_DOC = 'https://dev.wildberries.ru/openapi/item-management'
OZ_DOC = 'https://docs.ozon.ru/api/seller/'
YM_DOC = 'https://yandex.ru/dev/market/partner-api/doc/ru/reference/'
KINDS = ('card_create', 'card_update', 'card_media', 'price', 'promo_join', 'promo_leave', 'review_reply', 'question_answer',
         'ads_minus', 'ads_cluster_bid', 'ads_campaign_pause')
SECRET_KEYS = {'authorization', 'api-key', 'api_key', 'token', 'access_token', 'password', 'secret', 'headers', 'credentials'}


class ReadPending(Exception):
    """Continue a documented read cursor on the next paced worker tick."""
    def __init__(self, cursor):
        self.cursor = cursor
        super().__init__('read_pending')


def clean(value):
    """Do not persist credential-shaped fields, even in upstream errors."""
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items() if str(k).lower() not in SECRET_KEYS}
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, str):
        import os
        for key in ('WB_API_TOKEN', 'OZON_API_KEY', 'YANDEX_API_TOKEN', 'OZON_PERFORMANCE_CLIENT_SECRET'):
            secret = os.getenv(key)
            if secret:
                value = value.replace(secret, '[скрыто]')
    return value


def has_secrets(value):
    if isinstance(value, dict):
        return any(str(k).lower() in SECRET_KEYS or has_secrets(v) for k, v in value.items())
    return isinstance(value, list) and any(has_secrets(v) for v in value)


def positive(value):
    return not isinstance(value, bool) and str(value).isascii() and str(value).isdigit() and int(value) > 0


def money(value):
    try:
        amount = Decimal(str(value))
        return amount.is_finite() and 0 < amount <= 1000000000 and amount.as_tuple().exponent >= -2
    except (InvalidOperation, ValueError, TypeError):
        return False


def media_url(value):
    try:
        parsed = urlsplit(value) if isinstance(value, str) else None
        if parsed is None or not parsed.netloc or parsed.username:
            return False
        if parsed.scheme == 'https':
            return True
        # HTTP is permitted only for this process's explicit loopback media base.
        from ..services.published_media import base_url
        base = base_url()
        import re
        return bool(base and base.startswith('http://') and value.startswith(base + '/media/') and
                    re.fullmatch(r'[A-Za-z0-9_-]{32,64}\.(png|jpg)', value[len(base + '/media/'):]))
    except ValueError:
        return False


EDITOR_PUBLICATION_NOTICE = 'Файл будет опубликован после настройки хранилища'


def editor_asset_id(value):
    """An internal authenticated image is a draft reference, never a public URL."""
    import re
    match = re.fullmatch(r'/api/v3/editor/assets/([A-Za-z0-9_-]+)/image', value) if isinstance(value, str) else None
    return match.group(1) if match else None


def has_editor_media(value):
    if isinstance(value, dict):
        return any(has_editor_media(v) for v in value.values())
    if isinstance(value, list):
        return any(has_editor_media(v) for v in value)
    return editor_asset_id(value) is not None


@dataclass(frozen=True)
class RequestSpec:
    method: str
    host: str
    path: str
    body: dict | list
    documentation: str

    def dump(self):
        return clean(asdict(self))


class ActionType:
    kind = ''

    def __init__(self, provider, payload, executor=None):
        self.provider, self.payload, self.executor = provider, payload, executor
        self.cursor = {}

    def manual_promo_exit(self, payload=None):
        p = self.payload if payload is None else payload
        return self.kind == 'promo_leave' and (
            self.provider == 'wb' or self.provider == 'ozon' and p.get('promo_type') != 'promocode')

    def validate(self, payload=None):
        p = self.payload if payload is None else payload
        errors = []
        if has_secrets(p):
            errors.append('Секреты и заголовки запрещены в payload')
        if self.provider == 'wb' and self.manual_promo_exit(p):
            errors.append('WB не публикует метод выхода из акции; требуется решение владельца')
        if self.provider == 'ym' and not positive(p.get('business_id')):
            errors.append('Нужен business_id кабинета Яндекс Маркета')
        identity = 'external_sku' if self.provider == 'wb' else 'offer_id'
        if self.kind.startswith('card_') or self.kind == 'price':
            if self.provider == 'wb' and self.kind == 'card_create':
                identity = 'offer_id'
            if not isinstance(p.get(identity), (str, int)) or not str(p[identity]).strip():
                errors.append('Нужен идентификатор товара: ' + identity)
            if self.provider == 'wb' and self.kind != 'card_create' and not positive(p.get('external_sku')):
                errors.append('external_sku WB должен быть положительным числом')
        if self.kind in ('card_create', 'card_update'):
            card = p.get('card')
            if not isinstance(card, dict) or not card:
                errors.append('Нужен объект card с полями площадки')
            else:
                required = ({'subjectID', 'variants'} if self.provider == 'wb' else
                            {'name', 'description_category_id', 'attributes', 'dimensions'} if self.provider == 'ozon' else
                            {'name', 'marketCategoryId', 'pictures', 'vendor', 'description'}) if self.kind == 'card_create' else set()
                # Ozon dimensions are separate native height/width/depth fields.
                if self.provider == 'ozon' and self.kind == 'card_create':
                    required = {'name', 'description_category_id', 'attributes', 'height', 'width', 'depth', 'dimension_unit', 'weight', 'weight_unit', 'price', 'currency_code'}
                if self.provider == 'ozon' and self.kind == 'card_update':
                    required = {'name', 'description_category_id', 'attributes', 'height', 'width', 'depth', 'dimension_unit', 'weight', 'weight_unit', 'price', 'currency_code'}
                if self.provider == 'ozon' and (not money(card.get('price')) or card.get('currency_code') != 'RUB'):
                    errors.append('Карточка Ozon требует положительную цену в RUB')
                if required - card.keys():
                    errors.append('Не заполнены поля card: ' + ', '.join(sorted(required - card.keys())))
                if self.provider == 'wb' and self.kind == 'card_update' and not {'sizes', 'dimensions', 'characteristics', 'vendorCode'} <= card.keys():
                    errors.append('WB card_update требует полную карточку: sizes, dimensions, characteristics, vendorCode')
                if self.provider == 'wb' and self.kind == 'card_create' and (not positive(card.get('subjectID')) or not isinstance(card.get('variants'), list) or len(card['variants']) != 1 or not isinstance(card['variants'][0], dict)):
                    errors.append('Одно действие создаёт один вариант WB с числовым subjectID')
        if self.kind == 'card_media':
            media = p.get('media')
            if not isinstance(media, list) or not 1 <= len(media) <= 30 or any(
                    not media_url(url) and not (p.get('factory') and editor_asset_id(url)) for url in media):
                errors.append('media: от 1 до 30 HTTPS-ссылок без паролей')
            if self.provider == 'ozon' and not positive(p.get('product_id')):
                errors.append('Для медиа Ozon нужен product_id')
        if self.kind == 'price':
            if not money(p.get('price')):
                errors.append('Цена должна быть положительным числом с точностью до копеек')
            if self.provider == 'wb':
                if money(p.get('price')) and Decimal(str(p['price'])) % 1:
                    errors.append('WB принимает целую цену в рублях')
                if not isinstance(p.get('discount'), int) or isinstance(p.get('discount'), bool) or not 0 <= p['discount'] <= 99:
                    errors.append('Скидка WB: целое число от 0 до 99')
        if self.kind.startswith('promo_'):
            if not str(p.get('promo_id', '')).strip():
                errors.append('Нужен promo_id')
            if self.provider == 'wb' and (not positive(p.get('promo_id')) or not positive(p.get('external_sku'))):
                errors.append('Нужны числовые promo_id и external_sku WB')
            if self.provider == 'ozon':
                if not positive(p.get('promo_id')) or not positive(p.get('product_id')):
                    errors.append('Нужны числовые promo_id и product_id Ozon')
                if self.manual_promo_exit(p):
                    errors.append('Ozon: явный выход доступен для промокодов; для других типов нужен подтверждённый лимит цены')
                if self.kind == 'promo_join' and not money(p.get('action_price')):
                    errors.append('Нужна положительная action_price')
            if self.provider == 'ym' and (not p.get('offer_id') or self.kind == 'promo_join' and not all(positive(p.get(k)) for k in ('price', 'action_price'))):
                errors.append('Нужны offer_id и целые price/action_price для скидочной акции ЯМ')
        if self.kind in ('review_reply', 'question_answer'):
            if not str(p.get('source_id', '')).strip():
                errors.append('Нужен source_id отзыва/вопроса')
            if not isinstance(p.get('text'), str) or not 2 <= len(p['text'].strip()) <= (3000 if self.provider == 'ozon' else 5000):
                errors.append('Текст ответа: от 2 до ' + ('3000' if self.provider == 'ozon' else '5000') + ' символов')
            if self.provider == 'ozon' and self.kind == 'question_answer' and not positive(p.get('sku')):
                errors.append('Для вопроса Ozon нужен sku')
            if self.provider == 'ym' and not positive(p.get('source_id')):
                errors.append('source_id ЯМ должен быть числом')
        if 'before' not in p or not isinstance(p.get('before'), dict):
            errors.append('Нужен before: снимок текущих значений из локального чтения; для нового товара {"exists": false}')
        elif not errors:
            expected = {'exists': False} if self.kind == 'card_create' else self.desired()
            if not covers(p['before'], expected):
                errors.append('before должен содержать прежние значения всех изменяемых полей')
            if self.kind == 'card_create' and p['before'].get('exists') is not False:
                errors.append('Создание разрешено только при before.exists=false')
        return errors

    def warnings(self):
        if self.provider == 'ozon' and self.kind == 'promo_join':
            return ['Предварительная схема нового метода акций Ozon: живая отправка заблокирована до сверки официальной схемы Money']
        if self.kind == 'card_media':
            return ['Проверка требует совпадения URL медиа при чтении назад; замена URL на CDN площадки потребует ручной сверки']
        return []

    def desired(self):
        p = self.payload
        if self.kind in ('card_create', 'card_update'):
            card = self.native_card()
            if self.provider == 'wb' and self.kind == 'card_create':
                variants = card.get('variants', [])
                card = {**(variants[0] if variants else {}), 'subjectID': card.get('subjectID')}
            if self.provider == 'ozon':
                # The attributes endpoint does not return price/currency. The
                # worker reads them in a separate paced step, including preflight.
                price, currency = card.pop('price'), card.pop('currency_code')
                return {'exists': True, 'card': card, 'price': str(price), 'currency_code': currency}
            return {'exists': True, 'card': card}
        if self.kind == 'card_media':
            return {'media': p['media']}
        if self.kind == 'price':
            return {'price': str(p['price']), **({'discount': p['discount']} if self.provider == 'wb' else {})}
        if self.kind.startswith('promo_'):
            return {'joined': self.kind == 'promo_join'}
        return {'text': p['text'].strip()}

    def native_card(self):
        p = self.payload
        card = dict(p['card'])
        if self.provider == 'wb':
            if self.kind == 'card_update':
                card['nmID'] = int(p['external_sku'])
            else:
                card['variants'] = [{**v, 'vendorCode': p['offer_id']} for v in card.get('variants', [])]
        elif self.provider == 'ozon':
            card['offer_id'] = str(p['offer_id'])
        else:
            card['offerId'] = str(p['offer_id'])
        return card

    def build_request(self):
        p, k, provider = self.payload, self.kind, self.provider
        if provider == 'wb':
            if k in ('card_create', 'card_update'):
                # https://dev.wildberries.ru/openapi/item-management#tag/listings
                return RequestSpec('POST', WB, '/content/v2/cards/' + ('upload' if k == 'card_create' else 'update'), [self.native_card()], WB_DOC)
            if k == 'card_media':
                # https://dev.wildberries.ru/openapi/item-management#tag/mediaFiles
                return RequestSpec('POST', WB, '/content/v3/media/save', {'nmId': int(p['external_sku']), 'data': p['media']}, WB_DOC)
            if k == 'price':
                # https://dev.wildberries.ru/openapi/item-management#tag/pricesAndDiscounts
                return RequestSpec('POST', 'https://discounts-prices-api.wildberries.ru', '/api/v2/upload/task', {'data': [{'nmID': int(p['external_sku']), 'price': int(Decimal(str(p['price']))), 'discount': p['discount']}]}, WB_DOC)
            if k == 'promo_join':
                # https://dev.wildberries.ru/openapi/promotion#tag/promoCalendar
                return RequestSpec('POST', 'https://dp-calendar-api.wildberries.ru', '/api/v1/calendar/promotions/upload', {'data': {'promotionID': int(p['promo_id']), 'uploadNow': True, 'nomenclatures': [int(p['external_sku'])]}}, 'https://dev.wildberries.ru/openapi/promotion#tag/promoCalendar')
            if k == 'promo_leave':
                raise ExecutionError('unsupported_wb_promo_leave')
            # https://dev.wildberries.ru/openapi/user-communication (POST creates a reply; PATCH edits it)
            return RequestSpec('POST' if k == 'review_reply' else 'PATCH', 'https://feedbacks-api.wildberries.ru', '/api/v1/feedbacks/answer' if k == 'review_reply' else '/api/v1/questions', {'id': p['source_id'], **({'text': p['text']} if k == 'review_reply' else {'answer': {'text': p['text']}, 'state': 'wbRu'})}, 'https://dev.wildberries.ru/openapi/user-communication')
        if provider == 'ozon':
            if k in ('card_create', 'card_update'):
                # https://docs.ozon.ru/api/seller/#operation/ProductAPI_ImportProducts
                return RequestSpec('POST', OZ, '/v3/product/import', {'items': [self.native_card()]}, OZ_DOC + '#operation/ProductAPI_ImportProducts')
            if k == 'card_media':
                # https://docs.ozon.ru/api/seller/#operation/ProductAPI_ImportProductPictures
                return RequestSpec('POST', OZ, '/v1/product/pictures/import', {'product_id': int(p['product_id']), 'images': p['media']}, OZ_DOC + '#operation/ProductAPI_ImportProductPictures')
            if k == 'price':
                # https://docs.ozon.ru/api/seller/#operation/ProductAPI_ImportProductsPrices
                return RequestSpec('POST', OZ, '/v1/product/import/prices', {'prices': [{'offer_id': p['offer_id'], 'price': str(p['price']), 'currency_code': 'RUB'}]}, OZ_DOC + '#operation/ProductAPI_ImportProductsPrices')
            if k.startswith('promo_'):
                # Official replacement of activate/deactivate, effective 19.10.2026:
                # https://dev.ozon.ru/start/563-Obnovlenie-metodov-raboty-s-aktsiiami-v-Seller-API-v2/
                body = {'action_id': int(p['promo_id'])}
                body.update({'products': [{'product_id': int(p['product_id']), 'action_price': {'value': str(p['action_price']), 'currency': 'RUB'}}]} if k == 'promo_join' else {'product_ids': [int(p['product_id'])]})
                return RequestSpec('POST', OZ, '/v1/actions/products/update' if k == 'promo_join' else '/v2/actions/products/deactivate', body, 'https://dev.ozon.ru/start/563-Obnovlenie-metodov-raboty-s-aktsiiami-v-Seller-API-v2/')
            # https://docs.ozon.ru/api/seller/#operation/ReviewAPI_CommentCreate
            # https://dev.ozon.ru/start/368-Metody-upravlenie-voprosami-otvetami-v-Seller-API
            return RequestSpec('POST', OZ, '/v1/review/comment/create' if k == 'review_reply' else '/v1/question/answer/create', {'text': p['text'], **({'review_id': p['source_id'], 'mark_review_as_processed': True} if k == 'review_reply' else {'question_id': p['source_id'], 'sku': int(p['sku'])})}, OZ_DOC)
        root = f"/v2/businesses/{int(p['business_id'])}"
        if k in ('card_create', 'card_update', 'card_media'):
            # https://yandex.ru/dev/market/partner-api/doc/ru/reference/business-offer-mappings/updateOfferMappings
            card = {'offerId': p['offer_id'], 'pictures': p['media']} if k == 'card_media' else self.native_card()
            return RequestSpec('POST', YM, root + '/offer-mappings/update', {'offerMappings': [{'offer': card}]}, YM_DOC + 'business-offer-mappings/updateOfferMappings')
        if k == 'price':
            # https://yandex.ru/dev/market/partner-api/doc/ru/reference/prices/updateBusinessPrices
            return RequestSpec('POST', YM, root + '/offer-prices/updates', {'offers': [{'offerId': p['offer_id'], 'price': {'value': float(p['price']), 'currencyId': 'RUR'}}]}, YM_DOC + 'prices/updateBusinessPrices')
        if k.startswith('promo_'):
            # https://yandex.ru/dev/market/partner-api/doc/ru/reference/promos/updatePromoOffers
            # https://yandex.ru/dev/market/partner-api/doc/ru/reference/promos/deletePromoOffers
            body = {'promoId': str(p['promo_id'])}
            body.update({'offers': [{'offerId': p['offer_id'], 'params': {'discountParams': {'price': int(p['price']), 'promoPrice': int(p['action_price'])}}}]} if k == 'promo_join' else {'offerIds': [p['offer_id']]})
            return RequestSpec('POST', YM, root + '/promos/offers/' + ('update' if k == 'promo_join' else 'delete'), body, YM_DOC + 'promos/' + ('updatePromoOffers' if k == 'promo_join' else 'deletePromoOffers'))
        if k == 'review_reply':
            # https://yandex.ru/dev/market/partner-api/doc/ru/reference/goods-feedback/updateGoodsFeedbackComment
            return RequestSpec('POST', YM, root + '/goods-feedback/comments/update', {'feedbackId': int(p['source_id']), 'comment': {'text': p['text']}}, YM_DOC + 'goods-feedback/updateGoodsFeedbackComment')
        # https://yandex.ru/dev/market/partner-api/doc/ru/reference/goods-questions/updateGoodsQuestionTextEntity
        return RequestSpec('POST', YM, root.replace('/v2/', '/v1/') + '/goods-questions/update', {'operationType': 'CREATE', 'parentEntityId': {'id': int(p['source_id']), 'type': 'QUESTION'}, 'text': p['text']}, YM_DOC + 'goods-questions/updateGoodsQuestionTextEntity')

    def call(self, method, host, path, body, *, write=False):
        data = self.executor.request(method, host, path, body, write=write)
        if not isinstance(data, dict) or data.get('error') or data.get('errors') or data.get('status') == 'ERROR':
            raise ExecutionError('source_rejected', details=clean(data))
        return data

    def submit(self):
        spec = self.build_request()
        data = self.call(spec.method, spec.host, spec.path, spec.body, write=True)
        result = data.get('result', data.get('data', data))
        if isinstance(result, dict) and (result.get('rejected') or result.get('rejectedOffers') or result.get('errors')):
            raise ExecutionError('source_rejected', details=clean(result))
        if self.provider == 'ozon' and self.kind == 'price':
            if not isinstance(result, list) or len(result) != 1 or result[0].get('errors') or result[0].get('updated') is not True:
                raise ExecutionError('source_rejected')
        return clean(data)

    def read_current(self):
        p, k, provider = self.payload, self.kind, self.provider
        if k == 'price' and provider in ('wb', 'ozon'):
            data = self.executor.price(p)
            if provider == 'ozon' and Decimal(data['seller_price']) != Decimal(data['price']):
                raise ExecutionError('promotion_controls_price')
            return {'price': str(data['price']), **({'discount': int(data['discount'])} if provider == 'wb' else {})}
        if provider == 'wb':
            if k in ('review_reply', 'question_answer'):
                # https://dev.wildberries.ru/openapi/user-communication#tag/Questions
                data = self.call('GET', 'https://feedbacks-api.wildberries.ru', '/api/v1/feedback' if k == 'review_reply' else '/api/v1/question', {'id': p['source_id']})
                raw = data.get('data', {})
                row = raw.get('feedback', raw) if k == 'review_reply' else raw.get('question', raw)
                if str(row.get('id')) != str(p['source_id']):
                    raise ExecutionError('source_contract_mismatch')
                return {'text': (row.get('answer') or {}).get('text', '')}
            if k.startswith('promo_'):
                # https://dev.wildberries.ru/openapi/promotion#tag/promoCalendar
                data = self.call('GET', 'https://dp-calendar-api.wildberries.ru', '/api/v1/calendar/promotions/nomenclatures', {'promotionID': int(p['promo_id']), 'inAction': True, 'limit': 1000, 'offset': self.cursor.get('offset', 0)})
                rows = data.get('data', {}).get('nomenclatures', [])
                found = self.membership(rows, 'id', p['external_sku'], False)
                if not found['joined'] and len(rows) >= 1000:
                    raise ReadPending({'offset': self.cursor.get('offset', 0) + 1000})
                return found
            # https://dev.wildberries.ru/openapi/item-management#tag/listings
            search = str(p.get('external_sku') or p.get('offer_id'))
            data = self.call('POST', WB, '/content/v2/get/cards/list', {'settings': {'cursor': {'limit': 100}, 'filter': {'textSearch': search, 'withPhoto': -1}}})
            rows = data.get('cards')
            if not isinstance(rows, list):
                raise ExecutionError('source_contract_mismatch')
            row = next((r for r in rows if str(r.get('nmID')) == search or r.get('vendorCode') == search), None)
            if row is None:
                if k == 'card_create' and len(rows) < 100:
                    return {'exists': False}
                raise ExecutionError('source_contract_mismatch')
            if k == 'card_media':
                return {'media': [r['big'] for r in row.get('photos', [])]}
            return {'exists': True, 'card': row}
        if provider == 'ozon':
            if k in ('review_reply', 'question_answer'):
                # https://docs.ozon.ru/api/seller/#operation/ReviewAPI_CommentList
                # https://dev.ozon.ru/start/368-Metody-upravlenie-voprosami-otvetami-v-Seller-API
                data = self.call('POST', OZ, '/v1/review/comment/list' if k == 'review_reply' else '/v1/question/answer/list', {'review_id': p['source_id'], 'limit': 100, 'sort_dir': 'DESC'} if k == 'review_reply' else {'question_id': p['source_id'], 'sku': int(p['sku'])})
                rows = data.get('comments' if k == 'review_reply' else 'answers')
                if not isinstance(rows, list) or data.get('has_next'):
                    raise ExecutionError('source_contract_mismatch')
                own = [r for r in rows if r.get('is_owner') is True or r.get('is_seller') is True]
                return {'text': own[0].get('text', '') if own else ''}
            if k.startswith('promo_'):
                # https://dev.ozon.ru/start/563-Obnovlenie-metodov-raboty-s-aktsiiami-v-Seller-API-v2/
                data = self.call('POST', OZ, '/v2/actions/products', {'action_id': int(p['promo_id']), 'limit': 100, 'last_id': ''})
                raw = data.get('result', data)
                return self.membership(raw.get('products'), 'id', p['product_id'], bool(raw.get('last_id')))
            # https://docs.ozon.ru/api/seller/#operation/ProductAPI_GetProductInfoList
            if k in ('card_create', 'card_update'):
                # https://docs.ozon.ru/api/seller/#operation/ProductAPI_GetProductAttributesV4
                data = self.call('POST', OZ, '/v4/product/info/attributes', {'filter': {'offer_id': [p['offer_id']], 'visibility': 'ALL'}, 'limit': 100})
                rows = data.get('result')
            else:
                data = self.call('POST', OZ, '/v3/product/info/list', {'offer_id': [p['offer_id']]})
                rows = data.get('items')
            if not isinstance(rows, list):
                raise ExecutionError('source_contract_mismatch')
            row = next((r for r in rows if r.get('offer_id') == p['offer_id']), None)
            if row is None:
                if k == 'card_create':
                    return {'exists': False}
                raise ExecutionError('source_contract_mismatch')
            if k == 'card_media':
                return {'media': row.get('images', [])}
            return {'exists': True, 'card': row}
        root = f"/v2/businesses/{int(p['business_id'])}"
        if k in ('review_reply', 'question_answer'):
            # https://yandex.ru/dev/market/partner-api/doc/ru/reference/goods-feedback/getGoodsFeedbackComments
            # https://yandex.ru/dev/market/partner-api/doc/ru/reference/goods-questions/getGoodsQuestionAnswers
            data = self.call('POST', YM, root + '/goods-feedback/comments' if k == 'review_reply' else root.replace('/v2/', '/v1/') + '/goods-questions/answers', {'feedbackId' if k == 'review_reply' else 'questionId': int(p['source_id'])})
            raw = data.get('result', {})
            rows = raw.get('comments' if k == 'review_reply' else 'answers')
            if not isinstance(rows, list) or raw.get('paging', {}).get('nextPageToken'):
                raise ExecutionError('source_contract_mismatch')
            own = [r for r in rows if r.get('canModify') is True]
            return {'text': own[0].get('text', '') if own else ''}
        if k.startswith('promo_'):
            # https://yandex.ru/dev/market/partner-api/doc/ru/reference/promos/getPromoOffers
            data = self.call('POST', YM, root + '/promos/offers', {'promoId': str(p['promo_id']), 'statuses': ['MANUALLY_ADDED', 'RENEWED', 'MINIMUM_FOR_PROMOS']})
            raw = data.get('result', {})
            return self.membership(raw.get('offers'), 'offerId', p['offer_id'], bool(raw.get('paging', {}).get('nextPageToken')))
        # https://yandex.ru/dev/market/partner-api/doc/ru/reference/business-offer-mappings/getOfferMappings
        # https://yandex.ru/dev/market/partner-api/doc/ru/reference/prices/getBusinessPrices
        data = self.call('POST', YM, root + ('/offer-prices' if k == 'price' else '/offer-mappings'), {'offerIds': [p['offer_id']]})
        rows = data.get('result', {}).get('offers' if k == 'price' else 'offerMappings')
        if not isinstance(rows, list):
            raise ExecutionError('source_contract_mismatch')
        matched = next((r for r in rows if r.get('offer', r).get('offerId') == p['offer_id']), None)
        row = dict(matched.get('offer', matched)) if matched is not None else None
        if row is not None and k in ('card_create', 'card_update'):
            if matched.get('mapping', {}).get('marketCategoryId'):
                row['marketCategoryId'] = matched['mapping']['marketCategoryId']
            row.setdefault('parameterValues', [])
        if row is None:
            if k == 'card_create':
                return {'exists': False}
            raise ExecutionError('source_contract_mismatch')
        if k == 'price':
            return {'price': str(row['price']['value'])}
        if k == 'card_media':
            return {'media': row.get('pictures', [])}
        return {'exists': True, 'card': row}

    @staticmethod
    def membership(rows, key, identity, truncated):
        if not isinstance(rows, list):
            raise ExecutionError('source_contract_mismatch')
        found = any(str(r.get(key)) == str(identity) for r in rows)
        if not found and truncated:
            raise ExecutionError('source_pagination_incomplete')
        return {'joined': found}

    def verify(self, after):
        return contains(after, self.desired())

    def needs_price_read(self):
        return self.provider == 'ozon' and self.kind in ('card_create', 'card_update')

    def read_card_price(self):
        # https://docs.ozon.ru/api/seller/#operation/ProductAPI_GetProductInfoPricesV5
        data = self.call('POST', OZ, '/v5/product/info/prices', {'filter': {'offer_id': [self.payload['offer_id']], 'visibility': 'ALL'}, 'limit': 100})
        row = next((r for r in data.get('items', []) if r.get('offer_id') == self.payload['offer_id']), None)
        if row is None or not isinstance(row.get('price'), dict) or not row['price'].get('currency_code'):
            raise ExecutionError('source_contract_mismatch')
        raw = row['price']
        if Decimal(str(raw.get('marketing_seller_price') or raw['price'])) != Decimal(str(raw['price'])):
            raise ExecutionError('promotion_controls_price')
        return {'price': str(raw['price']), 'currency_code': raw['currency_code']}

    def poll(self, response):
        """Only reads; None means processing, errors never resubmit the write."""
        if self.provider == 'ozon' and self.kind in ('card_create', 'card_update'):
            # https://docs.ozon.ru/api/seller/#operation/ProductAPI_GetImportProductsInfo
            task = response.get('result', {}).get('task_id')
            if not task:
                raise ExecutionError('source_contract_mismatch', uncertain=True)
            data = self.call('POST', OZ, '/v1/product/import/info', {'task_id': task})
            items = data.get('result', {}).get('items')
            if not isinstance(items, list) or not items:
                return None
            if any(r.get('errors') or r.get('status') == 'failed' for r in items):
                raise ExecutionError('source_import_failed', details=clean(items))
            return all(r.get('status') == 'imported' for r in items)
        if self.provider == 'wb' and self.kind in ('card_create', 'card_update'):
            # WB returns no task id: errors/list plus the card read-back are the status protocol.
            # https://dev.wildberries.ru/openapi/item-management#tag/listings
            data = self.call('POST', WB, '/content/v2/cards/error/list', {'cursor': {'limit': 100, **self.cursor}, 'order': {'ascending': True}})
            raw = data.get('data')
            rows = raw.get('items') if isinstance(raw, dict) else None
            if not isinstance(rows, list):
                raise ExecutionError('source_contract_mismatch')
            identity = self.payload.get('offer_id') or self.payload.get('card', {}).get('vendorCode')
            if any(identity in (r.get('vendorCodes') or []) or r.get('vendorCode') == identity for r in rows):
                raise ExecutionError('source_import_failed', details=clean([r for r in rows if identity in (r.get('vendorCodes') or []) or r.get('vendorCode') == identity]))
            if raw.get('cursor', {}).get('next'):
                after = {k: raw['cursor'].get(k) for k in ('updatedAt', 'batchUUID')}
                if not all(after.values()) or after == self.cursor:
                    raise ExecutionError('source_pagination_incomplete')
                raise ReadPending(after)
            return True
        if self.provider == 'wb' and self.kind == 'price':
            # https://dev.wildberries.ru/openapi/item-management#tag/pricesAndDiscounts
            task = response.get('data', {}).get('id')
            if not task:
                raise ExecutionError('source_contract_mismatch', uncertain=True)
            data = self.call('GET', 'https://discounts-prices-api.wildberries.ru', '/api/v2/history/tasks', {'uploadID': task})
            status = (data.get('data') or {}).get('status')
            if status in (4, 5, 6):
                raise ExecutionError('source_import_failed', details=clean(data.get('data')))
            return status == 3
        return True


def contains(actual, expected):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and contains(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(contains(a, b) for a, b in zip(actual, expected))
    if isinstance(expected, (int, float, str)) and isinstance(actual, (int, float, str)):
        try:
            return Decimal(str(actual)) == Decimal(str(expected))
        except InvalidOperation:
            pass
    return actual == expected


def covers(snapshot, desired):
    """An empty before object must never bypass the stale-preview guard."""
    if isinstance(desired, dict):
        return isinstance(snapshot, dict) and all(k in snapshot and covers(snapshot[k], v) for k, v in desired.items())
    return snapshot is not None


class CardCreate(ActionType): kind = 'card_create'
class CardUpdate(ActionType): kind = 'card_update'
class CardMedia(ActionType): kind = 'card_media'
class Price(ActionType): kind = 'price'
class PromoJoin(ActionType): kind = 'promo_join'
class PromoLeave(ActionType): kind = 'promo_leave'
class ReviewReply(ActionType): kind = 'review_reply'
class QuestionAnswer(ActionType): kind = 'question_answer'
class AdsMinus(ActionType):
    kind = 'ads_minus'
    host = 'https://advert-api.wildberries.ru'

    def validate(self, payload=None):
        p = self.payload if payload is None else payload
        before = p.get('before')
        if (self.provider != 'wb' or not all(positive(p.get(key)) for key in ('campaign_id', 'external_sku'))
                or not isinstance(before, dict) or not self.valid_terms(before.get('norm_queries'))
                or not self.valid_terms(p.get('norm_queries'))):
            return ['Нужны кабинет WB и полный список минус-фраз до и после изменения']
        return super().validate(p)

    @staticmethod
    def valid_terms(terms):
        return isinstance(terms, list) and len(terms) <= 1000 and all(
            isinstance(term, str) and term.strip() and not any(ord(c) < 32 for c in term) for term in terms)

    def desired(self):
        return {'norm_queries': self.payload['norm_queries']}

    def ids(self):
        return {'advert_id': int(self.payload['campaign_id']), 'nm_id': int(self.payload['external_sku'])}

    def build_request(self):
        return RequestSpec('POST', self.host, '/adv/v0/normquery/set-minus', {**self.ids(), **self.desired()},
                           'https://dev.wildberries.ru/openapi/promotion')

    def submit(self):
        spec = self.build_request()
        return self.call(spec.method, spec.host, spec.path, spec.body, write=True)

    def read_current(self):
        ids = self.ids()
        data = self.call('POST', self.host, '/adv/v0/normquery/get-minus', {'items': [ids]})
        items = data.get('items') if isinstance(data, dict) else None
        if isinstance(items, list):
            for item in items:
                if (isinstance(item, dict) and all(item.get(key) == value for key, value in ids.items())
                        and self.valid_terms(item.get('norm_queries'))):
                    return {'norm_queries': sorted(set(item['norm_queries']))}
        raise ExecutionError('source_contract_mismatch')

    def verify(self, after):
        return after == self.desired()


class AdsClusterBid(ActionType):
    kind = 'ads_cluster_bid'
    host = AdsMinus.host
    docs = 'https://dev.wildberries.ru/openapi/promotion'

    def validate(self, payload=None):
        p = self.payload if payload is None else payload
        phrase = p.get('phrase')
        if (self.provider != 'wb' or not all(positive(p.get(key)) for key in ('campaign_id', 'external_sku'))
                or not AdsMinus.valid_terms([phrase]) or clean(phrase) != phrase
                or type(p.get('bid')) is not int or not money(p['bid'])
                or not isinstance(p.get('before'), dict) or not money(p['before'].get('bid'))):
            return ['Нужны кампания, SKU, кластер и ставки WB до и после изменения']
        return super().validate(p)

    def desired(self):
        return {'bid': self.payload['bid']}

    @staticmethod
    def key(payload):
        return int(payload['campaign_id']), int(payload['external_sku']), payload['phrase']

    @classmethod
    def request_for(cls, payloads):
        if not 1 <= len(payloads) <= 100 or len({cls.key(p) for p in payloads}) != len(payloads):
            raise ExecutionError('source_contract_mismatch')
        bids = [dict(advert_id=aid, nm_id=sku, norm_query=term, bid=p['bid'])
                for p in payloads for aid, sku, term in [cls.key(p)]]
        return RequestSpec('POST', cls.host, '/adv/v0/normquery/bids', {'bids': bids}, cls.docs)

    def build_request(self):
        return self.request_for([self.payload])

    def submit(self):
        spec = self.build_request()
        return self.call(spec.method, spec.host, spec.path, spec.body, write=True)

    def read_bids(self, payloads):
        pairs = sorted({self.key(p)[:2] for p in payloads})
        expected = {self.key(p) for p in payloads}
        data = self.call('POST', self.host, '/adv/v0/normquery/get-bids',
                         {'items': [dict(advert_id=aid, nm_id=sku) for aid, sku in pairs]})
        if not isinstance(data, dict) or not isinstance(data.get('bids'), list):
            raise ExecutionError('source_contract_mismatch')
        bids = {}
        for row in data['bids']:
            if not isinstance(row, dict):
                raise ExecutionError('source_contract_mismatch')
            key = row.get('advert_id'), row.get('nm_id'), row.get('norm_query')
            if not isinstance(key[2], str) or type(key[0]) is not int or type(key[1]) is not int:
                raise ExecutionError('source_contract_mismatch')
            if key not in expected:
                continue
            value = row.get('bid')
            if row.get('bid_kopecks') is not None:
                kopecks = row['bid_kopecks']
                if not positive(kopecks):
                    raise ExecutionError('source_contract_mismatch')
                value = Decimal(int(kopecks)) / 100
            if key in bids or not money(value):
                raise ExecutionError('source_contract_mismatch')
            bids[key] = {'bid': str(value)}
        return bids

    def read_current(self):
        return self.read_bids([self.payload]).get(self.key(self.payload), {})


class AdsCampaignPause(ActionType):
    kind = 'ads_campaign_pause'

    def validate(self, payload=None):
        p = self.payload if payload is None else payload
        if self.provider != 'wb' or not positive(p.get('campaign_id')) or p.get('before') != {'status': 9}:
            return ['Для паузы нужна активная кампания WB']
        return super().validate(p)

    def desired(self):
        return {'status': 11}

    def build_request(self):
        return RequestSpec('GET', AdsMinus.host, '/adv/v0/pause',
                           {'id': int(self.payload['campaign_id'])}, AdsClusterBid.docs)

    def submit(self):
        spec = self.build_request()
        return self.call(spec.method, spec.host, spec.path, spec.body, write=True)

    def read_current(self):
        data = self.call('GET', AdsMinus.host, '/adv/v1/promotion/count', {})
        if not isinstance(data, dict) or not isinstance(data.get('adverts'), list):
            raise ExecutionError('source_contract_mismatch')
        campaign = int(self.payload['campaign_id'])
        for group in data['adverts']:
            if not isinstance(group, dict):
                raise ExecutionError('source_contract_mismatch')
            if any(isinstance(ad, dict) and ad.get('advertId') == campaign for ad in group.get('advert_list') or []):
                return {'status': group.get('status')}
        return {}

    def warnings(self):
        from ..services.ads_bid import LIMIT_NOTICE
        return [LIMIT_NOTICE]


TYPES = {cls.kind: cls for cls in (CardCreate, CardUpdate, CardMedia, Price, PromoJoin, PromoLeave, ReviewReply, QuestionAnswer,
                                 AdsMinus, AdsClusterBid, AdsCampaignPause)}


def action_type(provider, kind, payload, executor=None):
    if provider not in ('wb', 'ozon', 'ym') or kind not in TYPES:
        raise ValueError('Неизвестная площадка или вид действия')
    return TYPES[kind](provider, payload, executor)
