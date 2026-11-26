from .money_v2 import per_session
"""Marketplace card quality from the loaded catalog: photos, description,
food characteristics, the declaration of conformity and dimensions.

Both marketplaces return card content with the catalog load; it is read from
the pages of the latest complete catalog load. WB cards carry everything; for
Ozon the listing rows (photos, moderation) are joined with the attribute rows
(description, composition, nutrition, video) by product id."""
import re
from collections import Counter
from datetime import date, timedelta
from . import calc_settings, product_names
from sqlalchemy import and_, false, or_, select, func
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceJob as Job, MarketplacePage as Page, MarketplaceOffer as Offer, MarketplaceFact as Fact
from ..models import SKU
from ..connectors.marketplace_work import content_row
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
    'dimensions': ('error', 'Габариты не прошли проверку'), 'moderation': ('error', 'Ozon не пропустил карточку'),
    'no_video': ('info', 'Нет видео'),
}
# Ozon attribute ids are global across categories.
OZON_REQUIRED = [
    ('composition', 'Состав', (8050,)), ('shelf_life', 'Срок годности', (7578,)),
    ('weight', 'Вес или объём', (4383, 4497, 8163)), ('energy', 'Калорийность', (7609,)),
    ('nutrition', 'Белки, жиры, углеводы', (7584, 7585, 7586)),
]
OZON_DESCRIPTION, OZON_RICH, OZON_VIDEO = 4191, 11254, (21841, 21845)
NO_NUTRITION = ('Вода питьевая',)
# Below this Ozon's content score is shown as needing work.
DOCUMENT_DAYS = calc_settings.PARAMETERS['card_audit.document_warning_days'].default


def latest_rows(db, tenant, provider):
    """Rows of the latest complete catalog load per account of a marketplace."""
    for account in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == provider)):
        job = db.scalar(select(Job).where(Job.tenant_id == tenant, Job.account_id == account.id, Job.kind == 'catalog', Job.status == 'done')
                        .order_by(Job.updated_at.desc()).limit(1))
        if not job: continue
        rows = [card for page in db.scalars(select(Page).where(Page.tenant_id == tenant, Page.job_id == job.id).order_by(Page.number)) for card in page.payload or []]
        yield account, job.updated_at, rows


def latest_cards(db, tenant):
    """WB cards of the latest complete catalog load per account, by nmID."""
    return {(account.id, str(card['nmID'])): (card, updated) for account, updated, rows in latest_rows(db, tenant, 'wb') for card in rows if card.get('nmID')}


def ozon_cards(db, tenant):
    """Ozon listing rows with their attributes, by SKU; loads made before the
    attributes step have no content and are skipped."""
    cards = {}
    for account, updated, rows in latest_rows(db, tenant, 'ozon'):
        content = {row['id']: row for row in rows if 'attributes' in row}
        if not content: continue
        scores = {str(row.get('sku')): row for row in rows if 'groups' in row}
        for row in rows:
            if content_row(row) or row.get('is_archived') or not row.get('sku'): continue
            cards[(account.id, str(row['sku']))] = (row, content.get(row.get('id')) or {}, scores.get(str(row['sku'])), updated)
    return cards


def field(name):
    """Ozon field names as a manager reads them: «Озон.Видео: ссылка» → «Видео»."""
    return re.sub(r'^Озон\.|: ссылка$|^#| JSON$', '', name).strip()


def score(row):
    """Ozon's content score: total and per group, with the fields Ozon asks to fill."""
    if not row: return None
    groups = [{'key': g.get('key'), 'name': g.get('name'), 'rating': g.get('rating'), 'weight': g.get('weight'),
               'improve': list(dict.fromkeys(field(a.get('name')) for a in g.get('improve_attributes') or [] if a.get('name')))} for g in row.get('groups') or []]
    # Points the card would gain if the group reached 100.
    for g in groups: g['gain'] = round((100-(g['rating'] or 0))*(g['weight'] or 0)/100, 1)
    return {'rating': row.get('rating'), 'groups': sorted(groups, key=lambda g: -g['gain'])}


def parse_day(value):
    """ISO or WB's «13.05.2031»."""
    text = str(value).strip()[:10]
    try: return date.fromisoformat(text)
    except ValueError: pass
    try: return date(int(text[6:10]), int(text[3:5]), int(text[:2]))
    except ValueError: return None


def first(value):
    value = value[0] if isinstance(value, list) and value else value
    return None if value in (None, '', []) else str(value)


VERDICTS = {'documents_missing': 'документы не загружены', 'documents_invalid': 'документы отклонены'}


def wb_details(card, today, warning_days=DOCUMENT_DAYS):
    """Key food facts and the declaration of a WB card."""
    values = {c.get('name'): c.get('value') for c in card.get('characteristics') or []}
    get = lambda *names: next((first(values.get(n)) for n in names if first(values.get(n))), None)
    # Composition and shelf life come as lists of parts.
    joined = lambda name: ', '.join(map(str, values[name])) if isinstance(values.get(name), list) and values[name] else first(values.get(name))
    nutrition = [get(n) for n in ('Пищевая ценность белки', 'Пищевая ценность жиры', 'Пищевая ценность углеводы')]
    facts = [('Состав', joined('Состав')), ('Срок годности', joined('Срок годности')),
             ('Вес, г', get('Вес товара без упаковки (г)', 'Вес товара с упаковкой (г)')), ('Объём, мл', get('Объем (мл)')),
             ('Калорийность на 100 г', get('Энергетическая ценность калории (на 100 гр.)')),
             ('Белки, жиры, углеводы', ' / '.join(n or '—' for n in nutrition) if any(nutrition) else None)]
    until = parse_day(get('Дата окончания действия сертификата/декларации') or '')
    verdict = (card.get('documents') or {}).get('overallVerdict') or {}
    reason = verdict.get('reason') or ''
    declaration = {'number': get('Номер декларации соответствия', 'Номер сертификата соответствия'),
                   'registered': str(parse_day(get('Дата регистрации сертификата/декларации') or '') or '') or None,
                   'until': str(until) if until else None, 'expired': bool(until and until < today),
                   'expiring': bool(until and today <= until < today+timedelta(days=warning_days)),
                   # WB status 1 — documents accepted; no verdict — not checked yet.
                   'verdict': VERDICTS.get(reason) or ('документы приняты' if verdict.get('status') == 1 else 'WB не проверял документы')}
    return [{'label': l, 'value': (v[:297]+'…' if len(v) > 300 else v) if v else None} for l, v in facts if v or l != 'Объём, мл'], declaration


def ozon_details(row, content):
    values = {a.get('id'): [v.get('value') for v in a.get('values') or [] if v.get('value') not in (None, '')] for a in content.get('attributes') or []}
    get = lambda *ids: next((', '.join(map(str, values[i])) for i in ids if values.get(i)), None)
    nutrition = [get(i) for i in (7584, 7585, 7586)]
    days = get(7578)
    facts = [('Состав', get(8050)), ('Срок годности', days and days+' дн.'), ('Вес, г', get(4383, 4497)), ('Объём, мл', get(8163)),
             ('Калорийность на 100 г', get(7609)), ('Белки, жиры, углеводы', ' / '.join(n or '—' for n in nutrition) if any(nutrition) else None)]
    return [{'label': l, 'value': (v[:297]+'…' if len(v) > 300 else v) if v else None} for l, v in facts if v or l not in ('Объём, мл', 'Вес, г') or not (get(8163) or get(4383, 4497))]


def check(card, today, warning_days=DOCUMENT_DAYS):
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
    elif end and end < today+timedelta(days=warning_days): issues.append(('declaration_expiring', f'до {end:%d.%m.%Y}'))
    if (card.get('dimensions') or {}).get('isValid') is False: issues.append(('dimensions', 'WB может считать логистику по завышенным габаритам'))
    if not card.get('video'): issues.append(('no_video', ''))
    return issues, photos, len(text)


def plain(html):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html or '')).strip()


def check_ozon(row, content):
    """Issues of one Ozon card as (code, detail)."""
    issues = []
    values = {a.get('id'): [v.get('value') for v in a.get('values') or [] if v.get('value') not in (None, '')] for a in content.get('attributes') or []}
    images = list(content.get('images') or row.get('images') or [])
    primary = content.get('primary_image') or (row.get('primary_image') or [None])[0]
    photos = len(images)+(1 if primary and primary not in images else 0)
    if not photos: issues.append(('no_photos', 'добавьте не меньше 5 фото'))
    elif photos < GOOD_PHOTOS: issues.append(('few_photos', f'{photos} из рекомендуемых {GOOD_PHOTOS}+'))
    text = plain(' '.join(values.get(OZON_DESCRIPTION, [])))
    # Rich content replaces the plain description on the product page.
    rich = bool(values.get(OZON_RICH))
    if not text and not rich: issues.append(('no_description', 'покупатель не видит описания товара'))
    elif len(text) < MIN_DESCRIPTION and not rich: issues.append(('short_description', f'{len(text)} знаков, лучше от {MIN_DESCRIPTION}'))
    nutrition = not (row.get('name') or '').startswith(NO_NUTRITION)
    missing = [title for code, title, ids in OZON_REQUIRED if (nutrition or code not in ('energy', 'nutrition'))
               and not (all if code == 'nutrition' else any)(values.get(i) for i in ids)]
    if missing: issues.append(('missing_fields', ', '.join(missing)))
    statuses = row.get('statuses') or {}
    errors = [e for e in row.get('errors') or [] if (e.get('level') or '').upper() not in ('ERROR_LEVEL_WARNING', 'WARNING')]
    if statuses.get('moderate_status') == 'declined' or statuses.get('validation_status') == 'fail' or statuses.get('status_failed') or errors:
        texts = [((e.get('texts') or {}).get('short_description') or e.get('code') or '') for e in errors]
        issues.append(('moderation', '; '.join(t for t in [statuses.get('status_name'), statuses.get('status_description'), *texts] if t)[:300]))
    if content and not all(content.get(k) for k in ('height', 'depth', 'width', 'weight')):
        issues.append(('dimensions', 'не указаны габариты или вес упаковки'))
    videos = {c.get('id') for c in content.get('complex_attributes') or [] if c.get('values')}
    if not videos & set(OZON_VIDEO): issues.append(('no_video', ''))
    return issues, photos, len(text)


@per_session
def audit(db, user):
    tenant, today = user['tenant_id'], moscow_today()
    marketplace_accounts = {account.id: account for account in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    accounts = {account.id: account.label for account in marketplace_accounts.values()}
    warning_days = calc_settings.get(db, tenant, 'card_audit.document_warning_days', 'wb')
    sales_days = {account.id: calc_settings.get(db, tenant, 'card_audit.sales_days', account.provider)
                  for account in marketplace_accounts.values()}
    offers = {(o.account_id, o.external_sku): o for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant))}
    ids = {o.sku_id for o in offers.values() if o.sku_id}
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_(ids)))} if ids else {}
    units = {(account_id, external): quantity for account_id, external, quantity in db.execute(select(
        Fact.account_id, Fact.external_sku, func.sum(Fact.quantity)).where(Fact.tenant_id == tenant,
        Fact.kind == 'sales', Fact.category == 'sale', Fact.day >= today-timedelta(days=max(sales_days.values(), default=7)), Fact.day < today,
        or_(*(and_(Fact.account_id == key, Fact.day >= today-timedelta(days=days))
              for key, days in sales_days.items())) if sales_days else false())
        .group_by(Fact.account_id, Fact.external_sku))}
    items, loaded = [], {}

    def add(provider, account_id, external, updated, issues, photos, length, **card):
        loaded[provider] = max(loaded.get(provider) or updated, updated)
        name = card.pop('name')
        offer = offers.get((account_id, external))
        sku = skus.get(offer.sku_id) if offer and offer.sku_id else None
        problems = [{'code': c, 'level': ISSUES[c][0], 'title': ISSUES[c][1], 'detail': d} for c, d in issues]
        items.append({'provider': provider, 'account_id': account_id, 'account': accounts.get(account_id, account_id),
                      'external_id': external, 'ref': provider+':'+account_id+':'+external,
                      'legacy_ref': external if provider == 'wb' else provider+':'+external,
                      'task_ref': (sku.id+':' if sku else '')+provider+':'+account_id+':'+external,
                      'legacy_task_ref': (sku.id+':' if sku else '')+provider+':'+external,
                      'updated_at': updated.isoformat() if updated else None,
                      'sku_id': sku.id if sku else None,
                      'name': product_names.display(sku.name if sku else None, name, offer.name if offer else None, external),
                      'card_name': name or (offer.name if offer else None), 'photos': photos, 'description': length,
                      'units_week': units.get((account_id, external), 0) or 0, 'issues': problems,
                      'errors': sum(1 for p in problems if p['level'] == 'error'), 'warnings': sum(1 for p in problems if p['level'] == 'warning'), **card})
    for (account_id, nm), (card, updated) in latest_cards(db, tenant).items():
        issues, photos, length = check(card, today, warning_days)
        facts, declaration = wb_details(card, today, warning_days)
        add('wb', account_id, nm, updated, issues, photos, length, name=card.get('title'), code=card.get('vendorCode') or '', facts=facts, declaration=declaration,
            subject=card.get('subjectName') or '', photo_url=((card.get('photos') or [{}])[0]).get('c246x328'), video=bool(card.get('video')),
            url=f'https://www.wildberries.ru/catalog/{nm}/detail.aspx')
    for (account_id, sku_code), (row, content, rating, updated) in ozon_cards(db, tenant).items():
        issues, photos, length = check_ozon(row, content)
        add('ozon', account_id, sku_code, updated, issues, photos, length, name=row.get('name'), code=row.get('offer_id') or '', content_rating=score(rating),
            facts=ozon_details(row, content), declaration=None,
            subject='', photo_url=(row.get('primary_image') or [None])[0] or ((row.get('images') or [None])[0]),
            video=not any(i[0] == 'no_video' for i in issues), url=f'https://www.ozon.ru/product/{sku_code}/')
    # Cards that sell first; within that, the most serious problems first.
    items.sort(key=lambda i: (-(i['errors'] > 0), -(i['warnings'] > 0), -i['units_week'], i['name']))
    summary = {code: sum(1 for i in items if any(p['code'] == code for p in i['issues'])) for code in ISSUES}
    rated = [i['content_rating']['rating'] for i in items if i.get('content_rating') and i['content_rating']['rating'] is not None]
    providers = {p: {'cards': sum(1 for i in items if i['provider'] == p), 'clean': sum(1 for i in items if i['provider'] == p and not i['errors'] and not i['warnings']),
                     'loaded_at': loaded.get(p)} for p in ('wb', 'ozon')}
    providers['ozon']['content_rating'] = round(sum(rated)/len(rated), 1) if rated else None
    providers['ozon']['low_rating'] = sum(1 for r in rated if r < calc_settings.get(db, tenant, 'card_audit.content_low_rating', 'ozon'))
    return {'loaded_at': max(loaded.values()) if loaded else None, 'items': items, 'summary': summary, 'cards': len(items), 'providers': providers,
            'clean': sum(1 for i in items if not i['errors'] and not i['warnings']),
            'issues': [{'code': c, 'level': l, 'title': t} for c, (l, t) in ISSUES.items()],
            'limitation': 'Ozon: документы и срок декларации не проверяются — их нет в характеристиках карточки.' if providers['ozon']['cards']
                          else 'Карточки Ozon появятся после следующей загрузки каталога Ozon.'}


def product(db, user, sku_id):
    """Cards of one product on both marketplaces with their open content tasks."""
    from ..models import Task
    data = audit(db, user)
    cards = [i for i in data['items'] if i['sku_id'] == sku_id]
    legacy_counts = Counter(c['legacy_task_ref'] for c in data['items'])
    aliases = {c['task_ref']: [c['task_ref'], *([c['legacy_task_ref']] if legacy_counts[c['legacy_task_ref']] == 1 else [])] for c in cards}
    tasks = {t.object_ref: {'id': t.id, 'title': t.title, 'role': t.role, 'status': t.status} for t in db.scalars(select(Task).where(
        Task.tenant_id == user['tenant_id'], Task.source == TASK_SOURCE, Task.object_ref.in_([ref for refs in aliases.values() for ref in refs] or ['']), Task.status.not_in(('done', 'cancelled'))))}
    for c in cards: c['task'] = next((tasks[ref] for ref in aliases[c['task_ref']] if ref in tasks), None)
    return {'cards': cards, 'limitation': data['limitation'], 'low_rating': calc_settings.get(db, user['tenant_id'], 'card_audit.content_low_rating', 'ozon')}


TASK_SOURCE = 'v2.content'


def content_task(db, user, ref, role, note):
    """A task to fix one card: what the audit found, Ozon's hints and the note."""
    from fastapi import HTTPException
    from ..models import Task
    from .operations import exception_task
    from .audit import log
    from .catalog_code_reservation import writer_lease
    writer_lease(db)
    cards = audit(db, user)['items']
    matches = [card for card in cards if card['task_ref'] == ref]
    if not matches:
        matches = [card for card in cards if card['legacy_task_ref'] == ref]
    if len(matches) > 1: raise HTTPException(409, 'Карточка есть в нескольких кабинетах; выберите точный кабинет')
    if not matches: raise HTTPException(404, 'Карточка не найдена в последней загрузке каталога')
    card = matches[0]
    # Raw catalog cards can exist before an offer is mapped. Lock their seller
    # account so repeated clicks and legacy upgrades serialize in that case too.
    db.scalar(select(Account).where(Account.tenant_id == user['tenant_id'],
        Account.id == card['account_id']).with_for_update())
    canonical = card['task_ref']
    same_legacy = sum(c['legacy_task_ref'] == card['legacy_task_ref'] for c in cards)
    existing = db.scalar(select(Task).where(Task.tenant_id == user['tenant_id'], Task.source == TASK_SOURCE,
        Task.object_ref == canonical, Task.status.not_in(('done', 'cancelled'))).with_for_update())
    if existing is None and same_legacy == 1:
        legacy = db.scalar(select(Task).where(Task.tenant_id == user['tenant_id'], Task.source == TASK_SOURCE,
            Task.object_ref == card['legacy_task_ref'], Task.status.not_in(('done', 'cancelled'))).with_for_update())
        if legacy:
            legacy.object_ref = canonical; legacy.version += 1
            db.flush()
    found = [i['title']+(f' ({i["detail"]})' if i['detail'] else '') for i in card['issues'] if i['level'] != 'info']
    hint = next((g for g in (card.get('content_rating') or {}).get('groups', []) if g['gain'] > 0 and g['improve']), None)
    if hint: found.append(f'рейтинг Ozon {card["content_rating"]["rating"]}: добавить {", ".join(hint["improve"]).lower()}')
    what = '; '.join(found) or 'проверить карточку'
    name = card['name']+(f' [{card["account"]}]' if same_legacy > 1 else '')
    title = f'Контент {"WB" if card["provider"] == "wb" else "Ozon"} {card["external_id"]} · {name}: {note or what}'
    task = exception_task(db, user['tenant_id'], TASK_SOURCE, canonical, title, role)
    if task.title != title[:200] or task.role != role: task.title, task.role = title[:200], role; task.version += 1
    db.flush()
    log(db, user, 'content.task', {'ref': canonical, 'account_id': card['account_id'], 'role': role, 'task_id': task.id})
    return task


def documents(db, user, sku_id):
    """Declarations of conformity of a product as WB cards carry them."""
    cards = [c for c in audit(db, user)['items'] if c['sku_id'] == sku_id]
    rows = {}
    for c in cards:
        d = c.get('declaration')
        if not d or not d['number']: continue
        row = rows.setdefault(d['number'], {**d, 'cards': []})
        row['cards'].append({'provider': c['provider'], 'external_id': c['external_id'], 'name': c['name'], 'url': c['url'], 'verdict': d['verdict']})
    missing = [{'external_id': c['external_id'], 'name': c['name'], 'url': c['url'], 'verdict': c['declaration']['verdict']}
               for c in cards if c['provider'] == 'wb' and not c['declaration']['number']]
    return {'declarations': sorted(rows.values(), key=lambda r: r['until'] or ''), 'missing': missing,
            'wb_cards': sum(1 for c in cards if c['provider'] == 'wb'), 'ozon_cards': sum(1 for c in cards if c['provider'] == 'ozon')}
