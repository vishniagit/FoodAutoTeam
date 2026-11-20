"""Ordered matching over saved feedback facts and local reply templates."""
from collections import Counter
from datetime import timedelta
import re

from fastapi import HTTPException
from sqlalchemy import select

from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from ..models import SKU
from . import platform_feedback, review_replies_v2
from .autopilot_planning import decision
from .marketplace_data_policy import business_day
from .buyer_conversations import SAFETY

WORD = re.compile(r'[^\W_]+')
ENDINGS = re.compile(r'(иями|ями|ами|ого|ему|ому|ыми|ими|иях|ию|ие|ия|ья|ую|юю|ая|яя|ые|ей|ой|ий|ый|ое|ее|ам|ям|ах|ях|ом|ем|ов|ев|ою|ею|а|я|ы|и|у|ю|е|о|ь)$')


def normalize(value):
    return (value or '').casefold().replace('ё', 'е').strip()


def stems(value):
    result = []
    for word in WORD.findall(normalize(value)):
        ending = ENDINGS.search(word) if len(word) > 3 and re.fullmatch('[а-я]+', word) else None
        result.append(word[:ending.start()] if ending and ending.start() >= 3 else word)
    return tuple(result)


def contains(tokens, choices):
    return any(tokens[index:index+len(pattern)] == pattern for pattern in choices
               for index in range(len(tokens) - len(pattern) + 1))


def first_name(value):
    if not isinstance(value, str):
        return ''
    name = value.strip().split(maxsplit=1)
    return name[0] if name and re.fullmatch(r"[^\W\d_]+(?:[-’'][^\W\d_]+)*", name[0]) and len(name[0]) <= 40 else ''


def media(raw):
    photo = any(raw.get(key) for key in ('photoLinks', 'photos', 'images', 'photos_amount'))
    raw_video = raw.get('video')
    video = bool((raw_video.get('link') or raw_video.get('uri') or raw_video.get('url'))
                 if isinstance(raw_video, dict) else raw_video)
    video = video or any(raw.get(key) for key in ('videos', 'videoLinks', 'videos_amount'))
    return {'photo': photo, 'video': video, 'either': photo or video, 'none': not (photo or video), 'any': True}


def validate_triggers(db, tenant, triggers):
    templates = {row.code for row in review_replies_v2.templates(db, tenant) if row.active}
    if any(trigger.template_code not in templates for trigger in triggers):
        raise HTTPException(422, 'Выберите действующий шаблон ответа')
    ids = {sku for trigger in triggers for sku in trigger.sku_ids}
    known = set(db.scalars(select(SKU.id).where(SKU.tenant_id == tenant, SKU.id.in_(ids))))
    if ids != known:
        raise HTTPException(404, 'Товар в триггере не найден в вашей организации')


def matches(trigger, words, item, raw, sku, tokens):
    if trigger.kind != 'any' and trigger.kind != item['kind']:
        return False
    if trigger.min_rating is not None or trigger.max_rating is not None:
        if item['rating'] is None or not (trigger.min_rating or 1) <= item['rating'] <= (trigger.max_rating or 5):
            return False
    return (not words or contains(tokens, words)) and media(raw)[trigger.media] and (
        not trigger.sku_ids or item['sku_id'] in trigger.sku_ids) and (
        not trigger.brand or sku and normalize(sku.brand) == normalize(trigger.brand)) and (
        not trigger.category or sku and normalize(sku.category) == normalize(trigger.category))


def render(text, rotation, buyer, product):
    variants = [part.strip() for part in re.split(r'\n\s*-{3,}\s*\n', text) if part.strip()]
    if not variants:
        return ''
    variant = variants[rotation % len(variants)]
    if not buyer:
        variant = re.sub(r',\s*\{имя\}|\{имя\}\s*,\s*', '', variant)
    answer = variant.replace('{имя}', buyer).replace('{товар}', product or 'товар').strip()
    return answer[:1].upper() + answer[1:] if not buyer else answer


def proposals(db, user, policy, settings, cursor, at, limit):
    today = business_day(at)
    query = platform_feedback.fact_query(user, db).add_columns(Account.account_key).where(
        Account.provider == policy.provider, Fact.day.between(today - timedelta(days=29), today))
    if settings.account_ids:
        query = query.where(Fact.account_id.in_(settings.account_ids))
    if settings.sku_ids:
        from ..marketplace_work_models import MarketplaceOffer
        query = query.where(MarketplaceOffer.sku_id.in_(settings.sku_ids))
    triggers = [(row, [stems(word) for word in row.words]) for row in settings.reply_triggers]
    stop_words = [stems(word) for row in settings.reply_triggers for word in row.stop_words]
    templates = {row.code: row for row in review_replies_v2.templates(db, policy.tenant_id) if row.active}
    counts, results, last = Counter(), [], ''
    for fact, provider, sku, sku_id, review, account_key in db.execute(query.order_by(Fact.day, Fact.id).execution_options(yield_per=200)):
        item = platform_feedback.normalized(fact, provider, sku, sku_id, fact.account_id, review)
        if item['answered'] or item['status'] not in platform_feedback.OPEN:
            continue
        raw = fact.raw or {}
        tokens = stems(item['text'])
        selected = next((trigger for trigger, words in triggers if matches(trigger, words, item, raw, sku, tokens)), None)
        issue = 'Стоп-слово: требуется ручная обработка' if contains(tokens, stop_words) else None
        if not issue and ((review and review.safety_flag) or any(word in normalize(item["text"]) for word in SAFETY)):
            issue = 'Обращение по безопасности: требуется ручная обработка'
        if not issue and not selected:
            continue
        key = f'{fact.day}/{fact.id}'
        kind = 'review_reply' if item['kind'] == 'review' else 'question_answer'
        template = templates.get(selected.template_code) if selected else None
        payload, answer = {}, ''
        if not issue and template:
            buyer = first_name(raw.get('buyer_first_name') or raw.get('userName'))
            rotation = counts[template.code]
            counts[template.code] += 1
            if review_replies_v2.factual_reply(render(template.text, rotation, '', 'товар')):
                answer = render(template.text, rotation, buyer, sku.name if sku else '')
                payload = platform_feedback.reply_payload(item, answer, account_key)
            else:
                issue = 'Шаблон требует ручной проверки'
        elif not issue:
            issue = 'Шаблон выключен или удалён: требуется ручная обработка'
        if key <= cursor:
            continue
        if len(results) == limit:
            return results, last
        last = key
        target = f'{fact.account_id}:{fact.kind}:{fact.source_id}'
        title = ('Отзыв' if item['kind'] == 'review' else 'Вопрос') + ' · ' + item['name']
        snapshot = {'fact_id': fact.id, 'version': item['version'], 'account_id': fact.account_id,
                    'template': template.code if template else None, 'template_version': template.version if template else None}
        results.append({**decision(target, title, snapshot, payload, reason=issue, blocked=not payload),
                        'action_kind': kind, 'display_before': {'message': item['text'], 'rating': item['rating']},
                        'display_after': {'text': answer} if payload else None,
                        'explanation': template.title if payload else None})
    return results, ''
