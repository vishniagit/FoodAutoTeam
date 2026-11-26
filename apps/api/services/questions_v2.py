"""Buyer questions: what waits for an answer, with an answer drafted
from the product card (composition, shelf life, nutrition, weight).
Read-only: the manager answers in the marketplace cabinet."""
import re
from datetime import datetime, timedelta, timezone
from . import calc_settings
from . import product_names
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceStream as Stream
from .marketplace_reports import today as moscow_today
from .money_v2 import catalog

# Checked in order; a question may get several facts.
TOPICS = [
    ('composition', 'Состав', r'состав|из чего|ингредиент|сахар|подсласт|эритрит|стеви|глютен|лактоз|аллерг|орех|арахис|желатин|красител|консервант|веган|халял|молок'),
    ('shelf_life', 'Срок годности', r'срок[а-я]* годност|сколько хран|хранит|годен|годн[оы]|свеж'),
    ('nutrition', 'Калорийность и БЖУ', r'калори|ккал|бжу|белк|углевод|жир[ыа ]|кето|гликем'),
    # «Сколько грамм белка» is about nutrition, not weight.
    # No card fact answers these; they show what buyers worry about.
    ('health', 'Здоровье и ограничения', r'беремен|грудн|вскармл|диабет|жильбер|ребен|ребён|детям|аллерг|противопоказ|можно ли (?:есть|кушать|пить|при)'),
    ('availability', 'Наличие', r'в наличи|в продаж|когда будет|когда появ|поступлен|закончил|верн[её]т'),
    ('price', 'Цена', r'подорож|цен[аыу]|дорож|дешевл|скидк'),
    ('weight', 'Вес и количество', r'вес\b|весит|сколько (?:шт|штук|в упаков|в коробк|банок|пакет)|граммовк|грамм(?! (?:бел|жир|углев|сахар|клетчат))|объ[её]м|литр|размер'),
]
FACT = {'composition': ('Состав',), 'shelf_life': ('Срок годности',), 'nutrition': ('Калорийность на 100 г', 'Белки, жиры, углеводы'),
        'weight': ('Вес, г', 'Объём, мл'), 'health': (), 'availability': (), 'price': ()}


def topics(text):
    plain = (text or '').lower().replace('ё', 'е')
    return [code for code, _, pattern in TOPICS if re.search(pattern, plain)]


def draft(codes, facts):
    """An answer from the card facts; None when the card has nothing to say."""
    values = {f['label']: f['value'] for f in facts if f['value']}
    parts = []
    if 'composition' in codes and values.get('Состав'): parts.append(f'Состав: {values["Состав"].rstrip(".…")}.')
    if 'shelf_life' in codes and values.get('Срок годности'): parts.append(f'Срок годности — {values["Срок годности"]}.')
    if 'nutrition' in codes and (values.get('Калорийность на 100 г') or values.get('Белки, жиры, углеводы')):
        kcal, bju = values.get('Калорийность на 100 г'), values.get('Белки, жиры, углеводы')
        parts.append('На 100 г: '+', '.join(p for p in (kcal and f'{kcal} ккал', bju and f'белки / жиры / углеводы — {bju} г') if p)+'.')
    if 'weight' in codes and (values.get('Вес, г') or values.get('Объём, мл')):
        parts.append(f'Вес — {values["Вес, г"]} г.' if values.get('Вес, г') else f'Объём — {values["Объём, мл"]} мл.')
    if not parts: return None
    return 'Здравствуйте! '+' '.join(parts)+' Если остались вопросы — пишите, будем рады помочь!'


def overview(db, user, provider_filter='all', start=None, end=None):
    from .content_v2 import latest_cards, wb_details, ozon_cards, ozon_details
    tenant, today = user['tenant_id'], moscow_today()
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider.in_(('wb','ozon')))) if provider_filter == 'all' or a.provider == provider_filter}
    offers, skus, photos = catalog(db, tenant)
    cards = {(a, nm): card for (a, nm), (card, _) in latest_cards(db, tenant).items()}
    ozon = None
    titles = {code: title for code, title, _ in TOPICS}
    now = datetime.now(timezone.utc)
    waiting, answered, recent = [], [], []
    history_days = calc_settings.get(db, tenant, 'feedback.questions_days', provider_filter)
    for f in db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.kind == 'questions', Fact.account_id.in_(accounts or ['']))):
        if start and f.day < start or end and f.day > end: continue
        raw = f.raw or {}
        details = raw.get('productDetails') or {}
        offer = offers.get((f.account_id, f.external_sku))
        sku = skus.get(offer.sku_id) if offer and offer.sku_id else None
        try: created = datetime.fromisoformat(str(raw.get('createdDate')).replace('Z', '+00:00'))
        except ValueError: created = None
        provider = accounts[f.account_id].provider
        channel = {'wb': 'WB', 'ozon': 'Ozon'}[provider]
        cabinet = {'wb': 'https://seller.wildberries.ru/feedback-and-questions/questions', 'ozon': 'https://seller.ozon.ru/'}[provider]
        item = {'id': f.source_id if provider == 'wb' else f.account_id+':'+f.source_id, 'channel': channel, 'cabinet_url': cabinet,
                'text': raw.get('text') or '', 'created_at': created.isoformat() if created else str(f.day), 'day': str(f.day),
                'hours': round((now-created).total_seconds()/3600) if created else None, 'status': f.category,
                'answer': (raw.get('answer') or {}).get('text') or None, 'nm_id': f.external_sku,
                'sku_id': sku.id if sku else None, 'name': product_names.display(sku.name if sku else None, offer.name if offer else None, product_names.fact_title(raw)),
                'code': sku.code if sku else details.get('supplierArticle') or '', 'photo_url': photos.get(sku.id) if sku else None,
                'url': f'https://www.wildberries.ru/catalog/{f.external_sku}/detail.aspx' if provider == 'wb' else f'https://www.ozon.ru/product/{f.external_sku}/'}
        provider_days = calc_settings.get(db, tenant, 'feedback.questions_days', provider)
        if f.day >= today-timedelta(days=provider_days):
            answer = (raw.get('answer') or {}).get('createDate')
            try: hours = (datetime.fromisoformat(answer.replace('Z', '+00:00'))-created).total_seconds()/3600 if answer and created else None
            except ValueError: hours = None
            recent.append((topics(item['text']), hours, item))
        if f.category == 'waiting':
            card = cards.get((f.account_id, f.external_sku))
            if provider == 'ozon':
                if ozon is None: ozon = ozon_cards(db, tenant)
                entry = ozon.get((f.account_id, f.external_sku))
                facts = ozon_details(entry[0], entry[1]) if entry else []
                has_card = bool(entry)
            else:
                facts = wb_details(card, today)[0] if card else []
                has_card = bool(card)
            codes = topics(item['text'])
            item['topics'] = [{'code': c, 'title': titles[c]} for c in codes]
            item['suggestion'] = draft(codes, facts)
            # Which card facts the answer needs but the card lacks.
            item['missing'] = [l for c in codes for l in FACT[c] if has_card and not any(x['label'] == l and x['value'] for x in facts)]
            waiting.append(item)
        elif f.category in ('answered', 'closed'): answered.append(item)
    waiting.sort(key=lambda i: i['created_at'])
    answered.sort(key=lambda i: i['created_at'], reverse=True)
    counts = {}
    for i in waiting:
        for t in i['topics']: counts[t['code']] = counts.get(t['code'], 0)+1
    times = sorted(h for _, h, _ in recent if h is not None)
    asked, products = {}, {}
    for codes, _, item in recent:
        for c in codes or ['other']: asked[c] = asked.get(c, 0)+1
        key = item['sku_id'] or item['channel']+':'+item['nm_id']
        p = products.setdefault(key, {'sku_id': item['sku_id'], 'name': item['name'], 'count': 0})
        p['count'] += 1
    titles['other'] = 'Другое'
    history = {'days': history_days, 'questions': len(recent), 'answered': len(times),
               'median_hours': round(times[len(times)//2]) if times else None, 'late': sum(1 for h in times if h >= 24),
               'topics': sorted(({'code': c, 'title': titles[c], 'count': n} for c, n in asked.items()), key=lambda t: (t['code'] == 'other', -t['count'])),
               'products': sorted(products.values(), key=lambda p: -p['count'])[:5]}
    from .marketplace_source_state import sources
    state = [s for s in sources(db, tenant, 'questions') if s['provider'] in ('wb','ozon') and (provider_filter == 'all' or s['provider'] == provider_filter)]
    updated = [row['updated_at'] for row in state if row['updated_at']]
    return {'sources': state, 'history': history, 'waiting': waiting, 'answered': answered[:100], 'enabled': any(row['enabled'] for row in state), 'updated_at': max(updated) if updated else None,
            'summary': {'waiting': len(waiting), 'over_day': sum(1 for i in waiting if (i['hours'] or 0) >= 24), 'drafted': sum(1 for i in waiting if i['suggestion']),
                        'topics': [{'code': c, 'title': titles[c], 'count': counts[c]} for c, _, _ in TOPICS if counts.get(c)]},
            'limitation': 'Ответы отправляются в кабинете соответствующей площадки.'}
