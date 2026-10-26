"""Paged reads of promotions, feedback and questions; no publishing methods."""
from datetime import datetime, time, timedelta

from .http import ResponseError
from .yandex_market import business_id, cursor, method, result, rows


def safe_question(raw):
    if raw.get('businessId') != business_id(): raise ResponseError('yandex_business_changed')
    return {key: raw[key] for key in ('questionIdentifiers','businessId','text','createdAt') if key in raw}


async def fetch(client, kind, since, until, checkpoint, params):
    business = business_id()
    if kind == 'reviews':
        data = result(await client.request(method(kind, f'/v2/businesses/{business}/goods-feedback'),
            {'dateTimeFrom': (datetime.combine(since, time())-timedelta(microseconds=1)).isoformat()+'+03:00', 'dateTimeTo': str(until+timedelta(days=1))+'T00:00:00+03:00',
             'reactionStatus': 'ALL'}, params=params))
        values = [{key: raw[key] for key in ('feedbackId','createdAt','needReaction','identifiers','description','statistics') if key in raw}
                  for raw in rows(data.get('feedbacks'))]
        token = cursor(data, checkpoint.get('cursor', ''))
        return values, {**checkpoint, 'cursor': token}, not token
    if kind == 'promos':
        if 'promos' not in checkpoint:
            data = result(await client.request(method(kind, f'/v2/businesses/{business}/promos'), {}))
            values = [{key: raw[key] for key in ('id','name','period','participating','assortmentInfo','mechanicsInfo','constraints') if key in raw} for raw in rows(data.get('promos'))]
            return [{**raw, '_sheet': 'promo'} for raw in values], {**checkpoint, 'promos': [raw['id'] for raw in values], 'promo_index': 0}, not values
        index = checkpoint['promo_index']; promotion = checkpoint['promos'][index]
        data = result(await client.request(method(kind, f'/v2/businesses/{business}/promos/offers'), {'promoId': promotion}, params=params))
        values = [{**{key: raw[key] for key in ('offerId','status','params','autoParticipatingDetails') if key in raw}, '_sheet': 'promo_offer', '_promo_id': promotion} for raw in rows(data.get('offers'))]
        token = cursor(data, checkpoint.get('cursor', ''))
        return values, {**checkpoint, 'cursor': token, 'promo_index': index if token else index+1}, not token and index+1 == len(checkpoint['promos'])
    if checkpoint.get('pending_questions'):
        question = checkpoint['pending_questions'][checkpoint.get('question_index', 0)]
        token = checkpoint.get('answer_cursor', '')
        data = result(await client.request(method(kind, f'/v1/businesses/{business}/goods-questions/answers'),
            {'questionId': question['questionIdentifiers']['id']}, params={'limit': 50, **({'pageToken': token} if token else {})}))
        answered = checkpoint.get('has_answer', False) or any(raw.get('canModify') is True and raw.get('status') == 'PUBLISHED' for raw in rows(data.get('answers')))
        next_token = cursor(data, token)
        if next_token: return [], {**checkpoint, 'answer_cursor': next_token, 'has_answer': answered}, False
        index = checkpoint.get('question_index', 0)+1
        next_page = {**checkpoint, 'question_index': index, 'answer_cursor': '', 'has_answer': False}
        if index == len(checkpoint['pending_questions']):
            next_page = {key: value for key, value in next_page.items() if key not in ('pending_questions','question_index','answer_cursor','has_answer')}
        return [{**question, '_answered': answered}], next_page, index == len(checkpoint['pending_questions']) and not checkpoint.get('cursor')
    data = result(await client.request(method(kind, f'/v1/businesses/{business}/goods-questions'),
        {'dateFrom': str(since), 'dateTo': str(until), 'needAnswer': False, 'sort': 'CREATED_AT_DESC'}, params=params))
    values = [safe_question(raw) for raw in rows(data.get('questions'))]
    token = cursor(data, checkpoint.get('cursor', ''))
    return [], {**checkpoint, 'cursor': token, 'pending_questions': values, 'question_index': 0}, not values and not token
