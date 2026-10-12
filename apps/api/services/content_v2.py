"""Marketplace card quality from the loaded catalog: photos, description,
food characteristics, the declaration of conformity and dimensions.

WB returns full cards with the catalog load; they are read from the pages of
the latest complete catalog load. Ozon's catalog list has no card content."""
from datetime import date, timedelta
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceJob as Job, MarketplacePage as Page, MarketplaceOffer as Offer
from ..models import SKU
from .marketplace_reports import today as moscow_today

# Characteristics a food card must have; any one name of a group is enough.
REQUIRED = [
    ('composition', 'Состав', ('Состав',)),
    ('shelf_life', 'Срок годности', ('Срок годности',)),
    ('weight', 'Вес или объём', ('Вес товара без упаковки (г)', 'Объем (мл)', 'Вес товара с упаковкой (г)')),
    ('energy', 'Калорийность', ('Энергетическая ценность калории (на 100 гр.)',)),
    ('nutrition', 'Белки, жиры, углеводы', ('Пищевая ценность белки', 'Пищевая ценность жиры', 'Пищевая ценность углеводы')),
    ('declaration', 'Номер декларации', ('Номер декларации соответствия', 'Номер сертификата соответствия')),
]
MIN_PHOTOS, GOOD_PHOTOS, MIN_DESCRIPTION = 3, 5, 1000
ISSUES = {
    'no_photos': ('error', 'Нет фото'), 'few_photos': ('warning', 'Мало фото'),
    'no_description': ('error', 'Нет описания'), 'short_description': ('warning', 'Короткое описание'),
    'missing_fields': ('warning', 'Не заполнены характеристики'), 'documents': ('error', 'WB не принял документы'),
    'declaration_expired': ('error', 'Декларация истекла'), 'declaration_expiring': ('warning', 'Декларация скоро истекает'),
    'dimensions': ('error', 'Габариты не прошли проверку WB'), 'no_video': ('info', 'Нет видео'),
}


def latest_cards(db, tenant):
    """WB cards of the latest complete catalog load per account, by nmID."""
    cards = {}
    for account in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == 'wb')):
        job = db.scalar(select(Job).where(Job.tenant_id == tenant, Job.account_id == account.id, Job.kind == 'catalog', Job.status == 'done')
                        .order_by(Job.updated_at.desc()).limit(1))
        if not job: continue
        for page in db.scalars(select(Page).where(Page.tenant_id == tenant, Page.job_id == job.id).order_by(Page.number)):
            for card in page.payload or []:
                if card.get('nmID'): cards[(account.id, str(card['nmID']))] = (card, job.updated_at)
    return cards


def parse_day(value):
    try: return date.fromisoformat(str(value)[:10])
    except ValueError: return None


def check(card, today):
    """Issues of one card as (code, detail)."""
    issues = []
    photos = len(card.get('photos') or [])
    if not photos: issues.append(('no_photos', 'добавьте не меньше 5 фото'))
    elif photos < GOOD_PHOTOS: issues.append(('few_photos', f'{photos} из рекомендуемых {GOOD_PHOTOS}+'))
    text = (card.get('description') or '').strip()
    if not text: issues.append(('no_description', 'покупатель не видит описания товара'))
    elif len(text) < MIN_DESCRIPTION: issues.append(('short_description', f'{len(text)} знаков, лучше от {MIN_DESCRIPTION}'))
    values = {c.get('name'): c.get('value') for c in card.get('characteristics') or []}
    filled = lambda n: values.get(n) not in (None, '', [])
    # Nutrition needs all three values; for the other groups one name is enough.
    missing = [title for code, title, names in REQUIRED if not (all if code == 'nutrition' else any)(filled(n) for n in names)]
    if card.get('subjectName') == 'Вода питьевая': missing = [m for m in missing if m not in ('Калорийность', 'Белки, жиры, углеводы')]
    if missing: issues.append(('missing_fields', ', '.join(missing)))
    verdict = ((card.get('documents') or {}).get('overallVerdict') or {}).get('reason') or ''
    if verdict in ('documents_missing', 'documents_invalid'):
        issues.append(('documents', 'документы не загружены' if verdict == 'documents_missing' else 'документы отклонены'))
    end = values.get('Дата окончания действия сертификата/декларации')
    end = parse_day(end[0] if isinstance(end, list) and end else end) if end else None
    if end and end < today: issues.append(('declaration_expired', f'до {end:%d.%m.%Y}'))
    elif end and end < today+timedelta(days=60): issues.append(('declaration_expiring', f'до {end:%d.%m.%Y}'))
    if (card.get('dimensions') or {}).get('isValid') is False: issues.append(('dimensions', 'WB может считать логистику по завышенным габаритам'))
    if not card.get('video'): issues.append(('no_video', ''))
    return issues, photos, len(text)


def audit(db, user):
    tenant, today = user['tenant_id'], moscow_today()
    offers = {(o.account_id, o.external_sku): o for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant))}
    ids = {o.sku_id for o in offers.values() if o.sku_id}
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_(ids)))} if ids else {}
    from .prices_v2 import overview
    try: units = {p['id']: p['units'] for p in overview(db, user)['items'] if p['provider'] == 'wb'}
    except Exception: units = {}
    items, loaded = [], None
    for (account_id, nm), (card, updated) in latest_cards(db, tenant).items():
        loaded = max(loaded, updated) if loaded else updated
        offer = offers.get((account_id, nm))
        sku = skus.get(offer.sku_id) if offer and offer.sku_id else None
        issues, photos, length = check(card, today)
        photo = ((card.get('photos') or [{}])[0]).get('c246x328')
        problems = [{'code': c, 'level': ISSUES[c][0], 'title': ISSUES[c][1], 'detail': d} for c, d in issues]
        items.append({'nm_id': nm, 'sku_id': sku.id if sku else None, 'name': card.get('title') or (sku.name if sku else nm),
                      'code': card.get('vendorCode') or '', 'subject': card.get('subjectName') or '', 'photo_url': photo,
                      'photos': photos, 'description': length, 'video': bool(card.get('video')),
                      'units_week': units.get(sku.id, 0) if sku else 0, 'issues': problems,
                      'errors': sum(1 for p in problems if p['level'] == 'error'), 'warnings': sum(1 for p in problems if p['level'] == 'warning'),
                      'url': f'https://www.wildberries.ru/catalog/{nm}/detail.aspx'})
    # Cards that sell first; within that, the most serious problems first.
    items.sort(key=lambda i: (-(i['errors'] > 0), -(i['warnings'] > 0), -i['units_week'], i['name']))
    summary = {code: sum(1 for i in items if any(p['code'] == code for p in i['issues'])) for code in ISSUES}
    return {'loaded_at': loaded, 'items': items, 'summary': summary, 'cards': len(items),
            'clean': sum(1 for i in items if not i['errors'] and not i['warnings']),
            'issues': [{'code': c, 'level': l, 'title': t} for c, (l, t) in ISSUES.items()],
            'limitation': 'Ozon: содержимое карточек пока не загружается — только список товаров.'}
