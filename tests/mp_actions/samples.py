"""Synthetic requests and documented response envelopes; no seller data."""
from copy import deepcopy
from apps.api.connectors.mp_actions import action_type

PAIRS = [(p, k) for p in ('wb', 'ozon', 'ym') for k in ('card_create', 'card_update', 'card_media', 'price', 'promo_join', 'promo_leave', 'review_reply', 'question_answer') if (p, k) != ('wb', 'promo_leave')]


def payload(provider, kind):
    p = {'sku_id':'test-sku','offer_id': 'test-offer', 'external_sku': '123', 'product_id': 100, 'sku': 101, 'business_id': 20,
         'source_id': '42', 'promo_id': '50', 'price': '100', 'discount': 10, 'action_price': '90',
         'promo_type': 'promocode', 'text': 'Спасибо за вопрос!', 'media': ['https://images.example/item.jpg']}
    if provider == 'wb':
        p['card'] = {'subjectID': 10, 'variants': [{'title': 'Чай', 'sizes': [{'skus': ['1234567890123']}]}]} if kind == 'card_create' else {'title': 'Чай', 'vendorCode': 'test-offer', 'sizes': [{'chrtID': 10, 'skus': ['1234567890123']}], 'dimensions': {'length': 10, 'width': 10, 'height': 10}, 'characteristics': []}
    elif provider == 'ozon':
        p['card'] = {'name': 'Чай', 'description_category_id': 10, 'type_id': 11, 'attributes': [], 'price': '100',
                     'currency_code': 'RUB', 'height': 10, 'width': 10, 'depth': 10, 'dimension_unit': 'mm', 'weight': 100, 'weight_unit': 'g'}
    else:
        p['card'] = {'name': 'Чай', 'marketCategoryId': 10, 'pictures': ['https://images.example/item.jpg'], 'vendor': 'Марка', 'description': 'Чай байховый'}
    adapter = action_type(provider, kind, p)
    after = adapter.desired()
    before = deepcopy(after)
    if kind == 'card_create': before = {'exists': False}
    elif kind == 'card_update': before['card']['title' if provider == 'wb' else 'name'] = 'Прежнее название'
    elif kind == 'card_media': before['media'] = ['https://images.example/old.jpg']
    elif kind == 'price': before['price'] = '110'
    elif kind.startswith('promo_'): before['joined'] = kind == 'promo_leave'; p['price_before']={'price':'110','discount':10}
    else: before['text'] = ''
    p['before'] = before
    return p


def body(provider='wb', kind='price'):
    return {'provider': provider, 'kind': kind, 'subject': 'sku:test-offer', 'payload': payload(provider, kind)}


def read_response(provider, kind, state):
    if kind == 'price':
        if provider == 'wb': return {'data': {'listGoods': [{'nmID': 123, 'discount': state['discount'], 'sizes': [{'price': float(state['price'])}]}]}}
        if provider == 'ozon': return {'items': [{'offer_id': 'test-offer', 'price': {'price': state['price'], 'currency_code': 'RUB'}}]}
        return {'status': 'OK', 'result': {'offers': [{'offerId': 'test-offer', 'price': {'value': float(state['price'])}}]}}
    if kind in ('review_reply', 'question_answer'):
        if provider == 'wb': return {'data': {'id': '42', 'answer': {'text': state['text']}}}
        if provider == 'ozon': return {('comments' if kind == 'review_reply' else 'answers'): [{'is_owner': True, 'text': state['text']}], 'has_next': False}
        return {'status': 'OK', 'result': {('comments' if kind == 'review_reply' else 'answers'): [{'canModify': True, 'text': state['text']}]}}
    if kind.startswith('promo_'):
        if provider == 'wb': return {'data': {'nomenclatures': [{'id': 123}] if state['joined'] else []}}
        if provider == 'ozon': return {'products': [{'id': 100}] if state['joined'] else []}
        return {'status': 'OK', 'result': {'offers': [{'offerId': 'test-offer'}] if state['joined'] else []}}
    if kind == 'card_media':
        if provider == 'wb': return {'cards': [{'nmID': 123, 'photos': [{'big': url} for url in state['media']]}]}
        if provider == 'ozon': return {'items': [{'offer_id': 'test-offer', 'images': state['media']}]}
        return {'status': 'OK', 'result': {'offerMappings': [{'offer': {'offerId': 'test-offer', 'pictures': state['media']}}]}}
    rows = [] if state.get('exists') is False else [state['card']]
    if provider == 'wb':
        return {'cards': [{**r, 'nmID': 123, 'vendorCode': 'test-offer'} for r in rows]}
    if provider == 'ozon':
        return {'result': [{**r, 'offer_id': 'test-offer'} for r in rows]}
    return {'status': 'OK', 'result': {'offerMappings': [{'offer': {**r, 'offerId': 'test-offer'}} for r in rows]}}


def write_response(provider, kind):
    if provider == 'ozon':
        if kind in ('card_create', 'card_update'): return {'result': {'task_id': 77}}
        if kind == 'price': return {'result': [{'offer_id': 'test-offer', 'updated': True, 'errors': []}]}
        if kind == 'review_reply': return {'comment_id': '1000'}
        if kind == 'question_answer': return {'answer_id': '1000'}
        return {'result': {}}
    if provider == 'wb': return {'data': {'id': 77}} if kind == 'price' else {'error': False, 'data': {}}
    return {'status': 'OK', 'result': {}}
