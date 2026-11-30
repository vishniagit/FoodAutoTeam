"""Transparent lexical topics; ratings and stored safety flags aren't inferred sentiment."""
import hashlib
import json
from decimal import Decimal

DEFAULT_TOPICS = [
    {'key': 'taste', 'name': 'Вкус', 'terms': ['вкус', 'горьк', 'сладк']},
    {'key': 'packaging', 'name': 'Упаковка', 'terms': ['упаков', 'короб', 'пакет']},
    {'key': 'delivery', 'name': 'Доставка', 'terms': ['достав', 'привез', 'поврежд']},
    {'key': 'shelf_life', 'name': 'Срок годности', 'terms': ['годност', 'просроч']},
    {'key': 'defects', 'name': 'Брак', 'terms': ['брак', 'слом', 'дефект']},
    {'key': 'price', 'name': 'Цена', 'terms': ['цен', 'дорог', 'стоим']},
]


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def normalize(text):
    return text.casefold().replace('ё', 'е')


def analyze(snapshot, *, include_evidence=True):
    groups, matched = {}, set()
    topic_terms = [(topic, [(term, normalize(term)) for term in topic['terms']]) for topic in snapshot['lexicon']['topics']]
    for review in sorted(snapshot['reviews'], key=lambda value: (-int(value['safety_flag']), value['rating'], value['id'])):
        normalized = normalize(review['text'])
        topics = []
        if review['safety_flag']:
            topics.append(('safety', 'Сигнал безопасности', []))
        for topic, prepared in topic_terms:
            terms = [term for term, normalized_term in prepared if normalized_term in normalized]
            if terms: topics.append((topic['key'], topic['name'], terms))
        for key, name, terms in topics:
            matched.add(review['id'])
            identity = fingerprint([review['sku_id'], key])
            cluster = groups.setdefault(identity, {'id': identity, 'sku_id': review['sku_id'], 'topic': key,
                'name': name, 'count': 0, 'negative_count': 0, 'safety_count': 0, 'rating_total': 0,
                'review_ids': [], 'evidence': []})
            cluster['count'] += 1; cluster['rating_total'] += review['rating']
            cluster['negative_count'] += int(review['rating'] <= 3)
            cluster['safety_count'] += int(review['safety_flag'])
            cluster['review_ids'].append(review['id'])
            if include_evidence and len(cluster['evidence']) < 6:
                offset = max(0, min((normalized.find(normalize(term)) for term in terms), default=0)-40)
                quote = review['text'][offset:offset+160]
                cluster['evidence'].append({'review_id': review['id'], 'version': review['version'],
                    'rating': review['rating'], 'quote': quote, 'matched_terms': terms,
                    'truncated': len(quote) < len(review['text']), 'offset': offset})
    clusters = []
    for value in groups.values():
        value['average_rating'] = str((Decimal(value.pop('rating_total'))/value['count']).quantize(Decimal('.01')))
        clusters.append(value)
    clusters.sort(key=lambda c: (-int(c['topic']=='safety'), -c['negative_count'], -c['count'], c['sku_id'], c['topic']))
    return {'clusters': clusters, 'selected_count': len(snapshot['reviews']), 'total_count': snapshot['total_count'],
        'matched_count': len(matched), 'unmatched_count': len(snapshot['reviews'])-len(matched),
        'unmatched_review_ids': [review['id'] for review in snapshot['reviews'] if review['id'] not in matched],
        'truncated_selection': snapshot['total_count'] > len(snapshot['reviews']),
        'method': 'Лексические подстроки; негатив — оценка 1–3, безопасность — ранее сохранённый флаг. Темы могут пересекаться. Отрицания и контекст не анализируются; качество на размеченной выборке не оценено.',
        'ai_used': False}
