"""What buyers complain about: complaint themes, ratings over time and
products whose rating is falling. Read-only, built from loaded reviews."""
import re
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from . import calc_settings
from ..workspace_models import Review
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from .marketplace_reports import today as moscow_today
from .money_v2 import catalog

# A review may fall into several themes; checked on reviews rated 1–4.
THEMES = [
    ('safety', 'Безопасность', 'Отравление, плесень, посторонний предмет — передать в контроль качества'),
    ('wrong_item', 'Пересорт и недовложение', 'Прислали не тот вкус или меньше, чем заказано — проверить сборку'),
    ('expiry', 'Срок годности', 'Короткий или истёкший срок, испорченный товар — проверить партии на складах'),
    ('damaged', 'Повреждение упаковки', 'Лопнула, помята, вскрыта при доставке — упаковка для отправки'),
    ('taste', 'Вкус и консистенция', 'Не понравился вкус, слипся, твёрдый — к технологу'),
    ('composition', 'Состав и сахар', 'Сомнения в составе, «без сахара», красители — описание в карточке'),
    ('price', 'Цена', 'Дорого за объём — цена и размер упаковки'),
    ('portion', 'Размер и вес', 'Мало, меньше, чем на фото — фото и вес в карточке'),
]
PATTERNS = {
    'safety': r'отрав|плесен|посторонн|камен|камуш|стекл|волос|насеком|червяк|жучк|личинк|аллерги|в больниц|рвот',
    'wrong_item': r'прислали не|пришел не|пришла не|пришло не|не то что|не тот|не та |вместо|пересорт|перепутал|недолож|недовлож|не хватает|не доложил|выслали вс|не ассорти|полностью [а-я]+ вкус|заказывала? [^.]{0,40} а (?:пришл|прислал|выслал)',
    'expiry': r'срок[а-я]* годност|просроч|истек|истёк|испорч|прогорк|до конца срока',
    'damaged': r'лопн|помят|порван|вскрыт|была открыт|были открыт|разбит|протек|поврежд|трещин|раздавл|деформ|рассыпал',
    'taste': r'невкус|не вкус|вкус[а-я]* (?:не|как)|не понрав|тверд|липн|слипш|слипл|сухо|сухая|сухой|солен|приторн|горч|горьк|кисл|химоз|привкус|запах|жестк|резин|мыл|послевкус|ароматизатор|на любителя|не зашел|не зашла',
    'composition': r'состав|сахар[ау]? |с сахаром|заменител|красител|подскочил|диабет|натуральн',
    'price': r'дорог|цен[аы]|завышен|дешевле|переплат|рубл|₽',
    'portion': r'мало[ ,.!)]|миним|маленьк|крошечн|как на картинк|как на фото|недовес|полбанки|грамм',
}
NEGATIVE = calc_settings.PARAMETERS['feedback.negative_rating'].default


def themes(text, rating, safety, negative=NEGATIVE):
    """Complaint themes of one review; 'other' for a low rating without a known theme."""
    if rating > 4: return []
    plain = ' '+(text or '').lower().replace('ё', 'е')+' '
    # Pros are praise even in a low review: keep only text outside «Достоинства: …».
    plain = re.sub(r'достоинства:.*?(?=недостатки:|комментарий:|$)', ' ', plain)
    found = [code for code in PATTERNS if re.search(PATTERNS[code], plain) or (code == 'safety' and safety)]
    if rating == 4: found = [c for c in found if c in ('safety', 'wrong_item', 'expiry', 'damaged')]
    if not found and rating <= negative: found = ['other']
    return found


def average(values):
    return str((Decimal(sum(values))/len(values)).quantize(Decimal('.01'))) if values else None


def overview(db, user, days=None, min_reviews=None):
    tenant = user['tenant_id']
    days = calc_settings.get(db, tenant, 'feedback.review_days') if days is None else days
    min_reviews = calc_settings.get(db, tenant, 'feedback.min_reviews') if min_reviews is None else min_reviews
    recent_days = calc_settings.get(db, tenant, 'feedback.recent_days')
    end = moscow_today()
    start, recent = end-timedelta(days=days), end-timedelta(days=recent_days)
    accounts = {a.id: a.provider for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    days_by = {(accounts[a], s): d for a, s, d in db.execute(select(Fact.account_id, Fact.source_id, Fact.day).where(
        Fact.tenant_id == tenant, Fact.kind == 'reviews')) if a in accounts}
    _, skus, photos = catalog(db, tenant)
    provider = {'WB': 'wb', 'Ozon': 'ozon', 'Яндекс Маркет': 'ym', 'YM': 'ym', 'ym': 'ym', 'wb': 'wb', 'ozon': 'ozon'}
    names = {code: (title, hint) for code, title, hint in THEMES}
    names['other'] = ('Без пояснения', 'Низкая оценка без понятной причины')
    by_theme = {code: {'code': code, 'title': names[code][0], 'hint': names[code][1], 'recent': 0, 'before': 0, 'products': {}, 'quotes': []} for code in names}
    products, weeks = {}, {}
    rows = []
    for r in db.scalars(select(Review).where(Review.tenant_id == tenant)):
        day = days_by.get((provider.get(r.channel, ''), r.source_id)) or r.created_at.date()
        if day < start or day >= end: continue
        rows.append((day, r))
    rows.sort(key=lambda x: x[0], reverse=True)
    for day, r in rows:
        negative = calc_settings.get(db, tenant, 'feedback.negative_rating', provider.get(r.channel))
        is_recent = day >= recent
        week = str(day-timedelta(days=day.weekday()))
        w = weeks.setdefault(week, {'week': week, 'count': 0, 'sum': 0, 'negative': 0})
        w['count'] += 1; w['sum'] += r.rating; w['negative'] += r.rating <= negative
        if r.sku_id in skus:
            p = products.setdefault(r.sku_id, {'id': r.sku_id, 'name': skus[r.sku_id].name, 'code': skus[r.sku_id].code, 'photo_url': photos.get(r.sku_id),
                                               'recent': [], 'before': [], 'themes': {}, 'negative': 0})
            p['recent' if is_recent else 'before'].append(r.rating)
            p['negative'] += is_recent and r.rating <= negative
        for code in themes(r.text, r.rating, r.safety_flag, negative):
            t = by_theme[code]
            t['recent' if is_recent else 'before'] += 1
            if r.sku_id in skus:
                t['products'][r.sku_id] = t['products'].get(r.sku_id, 0)+1
                if is_recent: products[r.sku_id]['themes'][code] = products[r.sku_id]['themes'].get(code, 0)+1
            if len(t['quotes']) < 3 and r.text and r.text != 'Без текста':
                t['quotes'].append({'id': r.id, 'day': str(day), 'rating': r.rating, 'text': r.text[:280],
                                    'sku_id': r.sku_id if r.sku_id in skus else None, 'name': skus[r.sku_id].name if r.sku_id in skus else None})
    # Themes: complaints over the last 30 days against the 60 days before, per 30 days.
    theme_list = []
    for t in by_theme.values():
        if not t['recent'] and not t['before']: continue
        top = sorted(t['products'].items(), key=lambda x: -x[1])[:3]
        theme_list.append({**t, 'before': round(t['before']*recent_days/max(days-recent_days, 1), 1),
                           'products': [{'id': i, 'name': skus[i].name, 'count': n} for i, n in top]})
    theme_list.sort(key=lambda t: (t['code'] != 'safety', t['code'] == 'other', -t['recent'], -t['before']))
    product_list = []
    for p in products.values():
        now_avg, was_avg = average(p['recent']), average(p['before'])
        change = str(Decimal(now_avg)-Decimal(was_avg)) if now_avg and was_avg else None
        falling = bool(change and len(p['recent']) >= min_reviews and len(p['before']) >= min_reviews and Decimal(change) <= Decimal('-0.3') and Decimal(now_avg) < Decimal('4.7'))
        main = max(p['themes'].items(), key=lambda x: x[1])[0] if p['themes'] else None
        product_list.append({'id': p['id'], 'themes': p['themes'], 'name': p['name'], 'code': p['code'], 'photo_url': p['photo_url'],
                             'reviews': len(p['recent']), 'average': now_avg, 'before': was_avg, 'change': change, 'falling': falling,
                             'negative': p['negative'],
                             'theme': {'code': main, 'title': names[main][0], 'count': p['themes'][main]} if main else None})
    product_list.sort(key=lambda p: (not p['falling'], Decimal(p['average'] or '6'), -p['reviews']))
    week_list = [{'week': w['week'], 'count': w['count'], 'average': str((Decimal(w['sum'])/w['count']).quantize(Decimal('.01'))), 'negative': w['negative']}
                 for w in sorted(weeks.values(), key=lambda w: w['week'])]
    return {'since': str(start), 'until': str(end-timedelta(days=1)), 'recent_since': str(recent), 'themes': theme_list, 'products': product_list, 'weeks': week_list,
            'summary': {'reviews': len(rows), 'recent': sum(1 for d, _ in rows if d >= recent),
                        'complaints': sum(t['recent'] for t in theme_list), 'falling': sum(1 for p in product_list if p['falling'])}}
