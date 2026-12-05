"""Card factory over local P4 snapshots, P7 dictionaries/actions and the AI queue.

No connector is instantiated here. Incomplete snapshots fail closed on update.
"""
import copy
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import aliased
from ..models import Task, now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact
from ..mp_action_models import MPCategory, MPAttribute, MPAttributeValue, MPAction
from ..workspace_v2_models import WorkspaceProductDetail
from ..connectors.mp_actions import action_type, media_url, clean
from ..domains.platform_v3.factory_schemas import CardForm
from . import content_v2, mp_catalog, mp_actions, platform_products as products
from .platform_core import authorize
from .pagination import utc

MISSING = 'Справочник категории не загружен — проверка обязательных полей неполная'
LOADING = 'Характеристики категории загружаются с площадки. Страница обновится сама, обычно в течение часа'
RETRY_AFTER = timedelta(hours=1)
LIMITS = {'wb': (60, 2000), 'ozon': (500, 6000), 'ym': (256, 6000)}
# https://seller.wildberries.ru/instructions/ru/ru/material/item-photo-rules
# https://docs.ozon.ru/global/products/requirements/media/image-requirements/
# https://yandex.ru/support/marketplace/ru/assortment/fields/images
MEDIA = {'wb': (700, 900, 32 * 1024 * 1024), 'ozon': (200, 200, 10 * 1024 * 1024),
         'ym': (200, 200, 10 * 1024 * 1024)}


def access(user, write=False):
    authorize(user, 'catalog.read')
    mp_actions.access(user, kind='card_create' if write else None)


def product_list(db, user, q='', limit=50):
    access(user)
    skus = [s for s in products.catalog(db, user, '') if not q or q.casefold() in (s.name+' '+s.code).casefold()][:limit]
    photos = dict(db.execute(select(WorkspaceProductDetail.sku_id, WorkspaceProductDetail.photo_url).where(
        WorkspaceProductDetail.tenant_id == user['tenant_id'], WorkspaceProductDetail.sku_id.in_([s.id for s in skus]))).all())
    return {'items': [{'id': s.id, 'code': s.code, 'name': s.name, 'photo_url': photos.get(s.id)} for s in skus],
            'reason': None if skus else 'нет данных: товары не найдены в реестре'}


def dictionary(attribute):
    data = attribute.data
    return bool(data.get('dictionary_id')) or str(data.get('type', '')).lower() == 'enum' and not data.get('allowCustomValues')


def categories(db, user, provider, q=''):
    access(user)
    query = select(MPCategory).where(MPCategory.tenant_id == user['tenant_id'], MPCategory.provider == provider)
    if provider != 'wb':
        # Ozon and Yandex Market take cards only in the last level of their
        # trees. WB stores subjects alone: their parents are a separate id space.
        child = aliased(MPCategory)
        query = query.where(~select(child.id).where(child.tenant_id == MPCategory.tenant_id, child.provider == MPCategory.provider,
                                                    child.parent_id == MPCategory.external_id).exists())
    if q: query = query.where(MPCategory.name.ilike('%'+q+'%'))
    rows = list(db.scalars(query.order_by(MPCategory.name, MPCategory.external_id).limit(100)))
    return {'items': [{'id': r.external_id, 'name': r.name, 'source': r.data.get('source', 'marketplace')} for r in rows],
            'reason': None if rows else MISSING}


def category_detail(db, user, provider, identity):
    access(user)
    row = db.scalar(select(MPCategory).where(MPCategory.tenant_id == user['tenant_id'], MPCategory.provider == provider,
                                             MPCategory.external_id == identity))
    attrs = list(db.scalars(select(MPAttribute).where(MPAttribute.tenant_id == user['tenant_id'], MPAttribute.provider == provider,
        MPAttribute.category_id == identity).order_by(MPAttribute.external_id))) if row else []
    complete = bool(row and row.attributes_loaded and all(not dictionary(a) or a.values_loaded for a in attrs))
    data = row.data if row else {}
    source = data.get('source', 'marketplace') if row else 'missing'
    loading = bool(not complete and (data.get('refresh_requested') or data.get('values_requested')))
    failure = None if complete or loading else data.get('attributes_reason') or data.get('values_reason')
    failed_at = data.get('failed_at')
    retry = not failure or not failed_at or utc(datetime.fromisoformat(failed_at)) + RETRY_AFTER <= now()
    return {'id': identity, 'name': row.name if row else identity, 'source': source,
            'complete': complete, 'reason': None if complete else LOADING if loading else failure or MISSING,
            'loading': loading, 'can_load': bool(row and source == 'marketplace' and not complete and not loading and retry and mp_catalog.enabled()),
            'attributes': [{'id': a.external_id, 'name': a.name, 'required': a.required,
                'type': 'numeric' if a.data.get('charcType') == 4 else str(a.data.get('type', 'text')).lower(),
                'dictionary': dictionary(a), 'values_loaded': a.values_loaded,
                'values': [{'id': v.external_id, 'value': v.value} for v in db.scalars(select(MPAttributeValue).where(
                    MPAttributeValue.tenant_id == user['tenant_id'], MPAttributeValue.provider == provider,
                    MPAttributeValue.category_id == identity, MPAttributeValue.attribute_id == a.external_id).order_by(MPAttributeValue.external_id))]}
                for a in attrs]}


def load_category(db, user, provider, identity):
    """Ask the worker for the category's characteristics and their allowed values."""
    access(user)
    if not mp_catalog.enabled():
        raise HTTPException(409, 'Загрузка справочников площадок выключена')
    try:
        mp_catalog.request_category(db, user, provider, identity, values=True)
    except ValueError:
        raise HTTPException(404, 'Категория не найдена в справочнике площадки')
    return category_detail(db, user, provider, identity)


def snapshots(db, user, sku):
    """Same catalog pages as P4; identity includes account and offer, never SKU alone."""
    offers = list(db.scalars(select(Offer).where(Offer.tenant_id == user['tenant_id'], Offer.sku_id == sku.id)))
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == user['tenant_id']))}
    raw = {('wb', account, external): copy.deepcopy(card)
           for (account, external), (card, _) in content_v2.latest_cards(db, user['tenant_id']).items()}
    for (account, external), (listing, card, _, _) in content_v2.ozon_cards(db, user['tenant_id']).items():
        raw[('ozon', account, external)] = copy.deepcopy({**listing, **card})
    for account, _, rows in content_v2.latest_rows(db, user['tenant_id'], 'ym'):
        for row in rows:
            card = {**(row.get('offer') or {})}
            if row.get('mapping', {}).get('marketCategoryId'):
                card['marketCategoryId'] = row['mapping']['marketCategoryId']
            card.setdefault('parameterValues', [])
            raw[('ym', account.id, str(card.get('offerId')))] = copy.deepcopy(card)
    return [(accounts[o.account_id], o, raw.get((accounts[o.account_id].provider, o.account_id, o.external_sku)))
            for o in offers if o.account_id in accounts]


def normalized_attributes(provider, raw):
    attrs = raw.get('characteristics' if provider == 'wb' else 'parameterValues' if provider == 'ym' else 'attributes', [])
    values = {}
    for a in attrs:
        identity = str(a.get('id', a.get('parameterId')))
        value = a.get('valueId', a.get('value')) if provider == 'ym' else a.get('value') if provider == 'wb' else a.get('values')
        if isinstance(value, list):
            value = value[0] if value else ''
        if isinstance(value, dict): value = value.get('dictionary_value_id') or value.get('value', '')
        values[identity] = str(value) if value is not None else ''
    return values


def photo_urls(provider, raw):
    rows = raw.get('photos', []) if provider == 'wb' else raw.get('images', []) if provider == 'ozon' else raw.get('pictures', [])
    return [p.get('big') if isinstance(p, dict) else p for p in rows if isinstance(p, str) or isinstance(p, dict) and p.get('big')]


def listing_form(provider, offer, raw, sku):
    raw = raw or {}
    category = raw.get('subjectID') if provider == 'wb' else raw.get('marketCategoryId') if provider == 'ym' else (
        str(raw['description_category_id'])+':'+str(raw['type_id']) if raw.get('description_category_id') and raw.get('type_id') else raw.get('description_category_id'))
    description = raw.get('description') or ''
    if provider == 'ozon':
        description = next((str(v.get('value', '')) for a in raw.get('attributes', []) if a.get('id') == 4191
                            for v in a.get('values', [])), '')
    dims = raw.get('dimensions') or {}
    if provider == 'ozon':
        factor = Decimal('.1') if raw.get('dimension_unit') == 'mm' else Decimal(1)
        dims = {k: Decimal(str(raw[v]))*factor for k, v in [('length', 'depth'), ('width', 'width'), ('height', 'height')] if raw.get(v)}
        if raw.get('weight'): dims['weightBrutto'] = Decimal(str(raw['weight']))/(1000 if raw.get('weight_unit') == 'g' else 1)
    ozon_brand = next((str(v.get('value', '')) for a in raw.get('attributes', []) if a.get('id') == 85
                       for v in a.get('values', [])), '') if provider == 'ozon' else ''
    return CardForm(provider=provider, mode='update', external_id=offer.external_sku, category_id=str(category or ''),
        title=raw.get('title') or raw.get('name') or sku.name, description=description, brand=raw.get('brand') or raw.get('vendor') or ozon_brand or sku.brand or '',
        attributes=normalized_attributes(provider, raw), photos=[{'url': u} for u in photo_urls(provider, raw)],
        length_cm=dims.get('length'), width_cm=dims.get('width'), height_cm=dims.get('height'),
        weight_g=Decimal(str(dims['weightBrutto']))*1000 if dims.get('weightBrutto') else None,
        price=raw.get('price') if provider == 'ozon' and raw.get('price') and Decimal(str(raw['price'])) > 0 else None)


def product(db, user, identity):
    access(user)
    sku = products.get(db, user, identity)
    detail = db.scalar(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id == user['tenant_id'], WorkspaceProductDetail.sku_id == sku.id))
    listings = []; photos = []
    if detail and detail.photo_url: photos.append({'url': detail.photo_url})
    for account, offer, raw in snapshots(db, user, sku):
        form = listing_form(account.provider, offer, raw, sku)
        if form.price is None:
            price = db.scalar(select(MarketplaceFact).where(MarketplaceFact.tenant_id == user['tenant_id'],
                MarketplaceFact.account_id == account.id, MarketplaceFact.external_sku == offer.external_sku,
                MarketplaceFact.kind == 'prices').order_by(MarketplaceFact.day.desc()).limit(1))
            if price is not None and price.amount is not None and price.amount > 0: form.price = price.amount
        listings.append({'provider': account.provider, 'external_id': offer.external_sku, 'article': offer.article,
            'loaded': raw is not None, 'category_id': form.category_id or None, 'form': form,
            'reason': None if raw else 'нет данных: полный снимок карточки не загружен'})
        photos.extend(p.model_dump() for p in form.photos if p.url not in {v['url'] for v in photos})
    from .ai_jobs import content_source
    source_facts = {key: str(value) for key, value in content_source(db, user, sku.id).items()}
    return {'id': sku.id, 'code': sku.code, 'name': sku.name, 'brand': sku.brand or '',
            'photo_url': photos[0]['url'] if photos else None, 'photos': photos, 'listings': listings,
            'source_facts': source_facts}


def native_attributes(form, category, existing):
    provider = form.provider
    key = 'characteristics' if provider == 'wb' else 'parameterValues' if provider == 'ym' else 'attributes'
    rows = copy.deepcopy(existing.get(key, []))
    identity_key = 'parameterId' if provider == 'ym' else 'id'
    attrs = {a['id']: a for a in category['attributes']}
    for identity, value in form.attributes.items():
        if identity not in attrs or not value.strip(): continue
        previous = next((a for a in rows if str(a.get(identity_key)) == identity), None)
        # Preserve multivalue/dictionary/native metadata unless the user changes it.
        if previous and normalized_attributes(provider, {key: [previous]}).get(identity) == value:
            continue
        rows = [a for a in rows if str(a.get(identity_key)) != identity]
        a = attrs[identity]; ident = int(identity) if identity.isdigit() else identity
        scalar = float(value) if a['type'] in ('integer', 'decimal', 'numeric') else value
        if provider == 'wb': row = {'id': ident, 'value': [scalar]}
        elif provider == 'ozon':
            row = {'id': ident, 'complex_id': 0, 'values': [{'dictionary_value_id': int(value), 'value': next(v['value'] for v in a['values'] if v['id'] == value)}] if a['dictionary'] else [{'value': str(scalar)}]}
        else: row = {'parameterId': ident, **({'valueId': int(value)} if a['dictionary'] else {'value': str(scalar)})}
        rows.append(row)
    # Explicitly clearing a displayed attribute removes it from the outgoing card.
    return [r for r in rows if str(r.get(identity_key)) not in form.attributes or form.attributes[str(r.get(identity_key))].strip()]


def validate(db, user, identity, form):
    access(user, write=True)
    sku = products.get(db, user, identity)
    category = category_detail(db, user, form.provider, form.category_id)
    errors = []; warnings = []
    def error(field, message): errors.append({'field': field, 'message': message})
    if not category['complete']: error('category_id', MISSING)
    if category['source'] == 'fixture': warnings.append('Фикстура справочника: доступен только сухой прогон; ID не являются категориями площадки')
    title_limit, text_limit = LIMITS[form.provider]
    for field, value, maximum in [('title', form.title, title_limit), ('description', form.description, text_limit)]:
        if not value.strip(): error(field, 'Обязательное поле')
        elif len(value) > maximum: error(field, f'Не больше {maximum} символов')
    if not form.brand.strip(): error('brand', 'Укажите бренд из данных товара')
    attributes = {a['id']: a for a in category['attributes']}
    for key, a in attributes.items():
        value = form.attributes.get(key, '')
        if a['required'] and not value.strip(): error('attributes.'+key, 'Обязательный атрибут: '+a['name'])
        if not value: continue
        if a['dictionary'] and value not in {v['id'] for v in a['values']}: error('attributes.'+key, 'Значение отсутствует в словаре: '+a['name'])
        if a['type'] in ('integer', 'decimal', 'numeric'):
            try:
                n = Decimal(value)
                if not n.is_finite() or abs(n) > Decimal('1e12') or a['type'] == 'integer' and n % 1: raise InvalidOperation
            except InvalidOperation: error('attributes.'+key, 'Нужно число: '+a['name'])
    from . import platform_editor
    from ..connectors.mp_actions import editor_asset_id, EDITOR_PUBLICATION_NOTICE
    form = form.model_copy(deep=True)
    exports = {a.id: a for a in platform_editor.assets(db, user, identity, media=True)} if any(editor_asset_id(p.url) for p in form.photos) else {}
    if not form.photos: error('photos', 'Добавьте фото товара из системы')
    minimum_w, minimum_h, maximum_bytes = MEDIA[form.provider]
    for i, photo in enumerate(form.photos):
        asset_id = editor_asset_id(photo.url)
        if asset_id:
            asset = exports.get(asset_id)
            if asset is None:
                error('photos', 'Экспорт редактора не найден у этого товара')
                continue
            photo.width, photo.height, photo.bytes = asset.width, asset.height, asset.bytes
            from .published_media import base_url, PENDING
            notice = PENDING if base_url() else EDITOR_PUBLICATION_NOTICE
            if notice not in warnings: warnings.append(notice)
        elif not media_url(photo.url): error('photos', 'Для площадки нужна HTTPS-ссылка на фото')
        if photo.width and photo.width < minimum_w or photo.height and photo.height < minimum_h:
            error('photos', f'Фото {i+1}: минимум {minimum_w} × {minimum_h} px')
        if photo.bytes and photo.bytes > maximum_bytes: error('photos', f'Фото {i+1}: превышен размер файла')
        if None in (photo.width, photo.height, photo.bytes): warnings.append(f'Фото {i+1}: нет данных о размерах или весе файла; проверьте перед публикацией')
    matches = [(a, o, raw) for a, o, raw in snapshots(db, user, sku) if a.provider == form.provider]
    current = next(((a, o, raw) for a, o, raw in matches if o.external_sku == form.external_id), None)
    if form.mode == 'create' and matches: error('mode', 'На площадке уже есть оффер товара — выберите обновление')
    if form.mode == 'update' and (current is None or current[2] is None): error('mode', 'Нет полного снимка существующей карточки; обновление заблокировано')
    existing = copy.deepcopy(current[2]) if current and current[2] else {}
    if current and form.mode == 'update' and form.category_id != listing_form(form.provider, current[1], existing, sku).category_id:
        error('category_id', 'Смену категории существующей карточки нужно согласовать отдельно')
    before = {'exists': True, 'card': clean(existing)} if form.mode == 'update' else {'exists': False}
    after = form.model_dump(mode='json')
    if errors: return dict(valid=False, complete=category['complete'], source=category['source'], errors=errors, warnings=warnings, before=before, after=after, draft=None)
    native_attrs = native_attributes(form, category, existing)
    if form.provider == 'ozon':
        brand_attribute = next((a for a in category['attributes'] if a['id'] == '85'), None)
        if brand_attribute:
            if brand_attribute['dictionary']:
                brand_value = next((v['id'] for v in brand_attribute['values'] if v['value'].casefold() == form.brand.casefold()), None)
                if brand_value is None: error('brand', 'Бренд отсутствует в загруженном словаре Ozon')
            else: brand_value = form.brand
            if brand_value:
                native_attrs = native_attributes(form.model_copy(update={'attributes': {**form.attributes, '85': brand_value}}), category, existing)
        elif form.mode == 'update':
            old_brand = listing_form('ozon', current[1], existing, sku).brand
            if form.brand != old_brand: error('brand', 'Для изменения бренда Ozon нужен загруженный атрибут «Бренд»')
    # Reuse P7's native validation, including cached dictionary membership.
    native_key = 'characteristics' if form.provider == 'wb' else 'parameterValues' if form.provider == 'ym' else 'attributes'
    check = mp_catalog.validate_card(form.provider, form.category_id, {native_key: native_attrs}, db=db, tenant=user['tenant_id'])
    for message in check['errors']: error('attributes', message)
    urls = [p.url for p in form.photos]
    payload = {'before': before}
    if form.provider == 'wb':
        card = {k: copy.deepcopy(v) for k, v in existing.items() if k in ('sizes', 'dimensions', 'characteristics', 'vendorCode', 'brand', 'title', 'description')}
        dims = {k: v for k, v in card.get('dimensions', {}).items() if k in ('length', 'width', 'height', 'weightBrutto')}
        for key, value in [('length', form.length_cm), ('width', form.width_cm), ('height', form.height_cm),
                           ('weightBrutto', form.weight_g/1000 if form.weight_g else None)]:
            if value is not None: dims[key] = float(value)
        if not all(dims.get(k) for k in ('length', 'width', 'height', 'weightBrutto')): error('dimensions', 'Укажите размеры упаковки и массу брутто')
        card.update(title=form.title, description=form.description, brand=form.brand, characteristics=native_attrs, dimensions=dims, vendorCode=current[1].article or sku.code if current else sku.code)
        if form.mode == 'create':
            if not sku.ean: error('barcode', 'У товара не задан штрихкод; получение новых штрихкодов выполняется отдельно')
            card['sizes'] = [{'techSize': '0', 'skus': [sku.ean]}]
            card = {'subjectID': int(form.category_id), 'variants': [card]}
            payload['offer_id'] = sku.code
        else: payload['external_sku'] = form.external_id
        warnings.append('Для новой карточки WB после получения nmID появится отдельный черновик отправки фото; его нужно подтвердить. Порядок сохранён в фабрике.')
    elif form.provider == 'ozon':
        cat = db.scalar(select(MPCategory).where(MPCategory.tenant_id == user['tenant_id'], MPCategory.provider == 'ozon', MPCategory.external_id == form.category_id))
        card = {k: copy.deepcopy(v) for k, v in existing.items() if k in ('height', 'width', 'depth', 'dimension_unit', 'weight', 'weight_unit', 'type_id', 'barcode', 'images', 'primary_image', 'complex_attributes')}
        for key, value in [('depth', form.length_cm), ('width', form.width_cm), ('height', form.height_cm)]:
            if value is not None: card[key] = float(value*10)
        if form.weight_g is not None: card['weight'] = float(form.weight_g)
        card.update(name=form.title, description_category_id=int(cat.data.get('description_category_id', form.category_id.split(':')[0])),
            type_id=cat.data.get('type_id', card.get('type_id', 0)), dimension_unit='mm', weight_unit='g',
            attributes=[a for a in native_attrs if str(a.get('id')) != '4191']+[{'id': 4191, 'complex_id': 0, 'values': [{'value': form.description}]}],
            images=urls, primary_image=urls[0], price=str(form.price or ''), currency_code='RUB')
        if not all(card.get(k) for k in ('height', 'width', 'depth', 'weight')): error('dimensions', 'Укажите размеры упаковки и массу брутто')
        if form.price is None: error('price', 'Для Ozon нужна положительная цена в рублях')
        payload['offer_id'] = current[1].article or sku.code if current else sku.code
        if form.mode == 'update':
            # P7's preflight requires a loaded price snapshot as well as attributes.
            from ..marketplace_work_models import MarketplaceFact
            price = db.scalar(select(MarketplaceFact).where(MarketplaceFact.tenant_id == user['tenant_id'],
                MarketplaceFact.account_id == current[0].id, MarketplaceFact.external_sku == form.external_id,
                MarketplaceFact.kind == 'prices').order_by(MarketplaceFact.day.desc()).limit(1))
            if price is None or price.amount is None: error('price', 'Нет загруженного снимка цены Ozon для сравнения')
            else: before.update(price=str(price.amount), currency_code='RUB')
    else:
        allowed = ('name', 'description', 'vendor', 'marketCategoryId', 'parameterValues', 'pictures', 'manufacturerCountries',
                   'weightDimensions', 'shelfLife', 'customsCommodityCode', 'commodityCodes', 'barcodes', 'vendorCode')
        card = {k: copy.deepcopy(v) for k, v in existing.items() if k in allowed}
        card.update(name=form.title, description=form.description, vendor=form.brand, marketCategoryId=int(form.category_id), parameterValues=native_attrs, pictures=urls)
        payload['offer_id'] = current[1].external_sku if current else sku.code
        account = current[0] if current else db.scalar(select(Account).where(Account.tenant_id == user['tenant_id'], Account.provider == 'ym'))
        if account is None or not account.account_key.isdigit(): error('account', 'Нет числового business_id кабинета Яндекс Маркета')
        else: payload['business_id'] = int(account.account_key)
    payload['card'] = card
    adapter = action_type(form.provider, 'card_'+form.mode, payload)
    for message in adapter.validate(): error('card', message)
    valid = not errors
    if valid:
        payload['factory'] = {'sku_id': sku.id, 'source': category['source'], 'form': after}
    media = None
    if valid and form.provider == 'wb' and form.mode == 'update' and urls != photo_urls('wb', existing):
        media = {'provider': 'wb', 'kind': 'card_media', 'subject': sku.id, 'payload': {
            'external_sku': form.external_id, 'media': urls, 'before': {'media': photo_urls('wb', existing)}, 'factory': payload['factory']}}
    return dict(valid=valid, complete=category['complete'], source=category['source'], errors=errors,
                warnings=warnings, before=before, after=after,
                media_draft=media,
                draft={'provider': form.provider, 'kind': 'card_'+form.mode, 'subject': sku.id, 'payload': payload} if valid else None)


def check_action(db, user, provider, kind, subject, payload):
    meta = payload.get('factory')
    if not isinstance(meta, dict): return ['Некорректный контекст фабрики']
    try:
        form = CardForm.model_validate(meta['form'])
        result = validate(db, user, meta['sku_id'], form)
    except (KeyError, ValueError, ValidationError): return ['Некорректная форма фабрики']
    if not result['valid']: return [e['message'] for e in result['errors']]
    draft = result.get('media_draft') if kind == 'card_media' else result['draft']
    if draft is None: return ['Медиа карточки уже изменились — повторите проверку']
    if (provider, kind, subject, payload) != (draft['provider'], draft['kind'], draft['subject'], draft['payload']):
        return ['Данные карточки или справочник изменились — повторите проверку']
    return []


def media_followup(db, row, after):
    """After WB create is verified, queue photos for a NEW human confirmation.

    The worker owns the transaction: parent completion, child draft and both
    audit events commit together. Re-reading verification cannot duplicate it.
    """
    meta = row.payload.get('factory', {})
    if row.provider != 'wb' or row.kind != 'card_create' or not meta or meta.get('source') == 'fixture': return
    if row.response.get('media_action_id'): return
    photos = meta.get('form', {}).get('photos', [])
    if not photos: return
    from types import SimpleNamespace
    from .platform_snapshots import current_actor
    from .audit import log
    card = after.get('card', {})
    payload = {'external_sku': str(card.get('nmID', '')), 'media': [p['url'] for p in photos],
               'before': {'media': photo_urls('wb', card)},
               'factory_followup': {'source_action_id': row.id, 'sku_id': meta['sku_id']}}
    errors = action_type('wb', 'card_media', payload).validate()
    try:
        user = current_actor(db, row.created_by, row.tenant_id)
        access(user, write=True)
    except HTTPException:
        errors.append('Права автора изменились; черновик фото должен создать менеджер')
    if errors:
        row.response = {**row.response, 'media_followup_reason': '; '.join(errors)}
        log(db, {'id': row.created_by, 'tenant_id': row.tenant_id}, 'factory.media_blocked', {'action_id': row.id, 'reason': row.response['media_followup_reason']})
        return
    created = mp_actions.create(db, user, [SimpleNamespace(provider='wb', kind='card_media', subject=row.subject, payload=payload)], commit=False)
    row.response = {**row.response, 'media_action_id': created['items'][0]['id']}
    log(db, user, 'factory.media_queued', {'action_id': row.id, 'media_action_id': row.response['media_action_id']})


def queue(db, user, *, stage=None, provider=None, assignee=None, has_issues=None, q='', limit=50, cursor=None, source=None,
          only_attention=False):
    """Compose snapshots and visible tasks in batches. No per-card SQL or connector calls.

    Counters describe the complete filtered selection, before the keyset window.
    The source audit includes issues on unmatched offers, which remain actionable.
    """
    from datetime import datetime, timezone
    from collections import Counter
    from ..workspace_models import Employee
    from .task_visibility import query_visible_tasks
    from . import attention_rules, dd2_attention, editor_queue_paging as paging
    from .pagination import utc
    access(user)
    filters = dict(stage=stage, provider=provider, assignee=assignee, has_issues=has_issues, q=q, source=source)
    if only_attention:
        filters['only_attention'] = True
    digest, mark, as_of = paging.scope(user, 'factory.queue', filters, cursor)
    tenant = user['tenant_id']
    cards = products.content_queue(db, user)
    tasks = list(db.scalars(query_visible_tasks(user).where(Task.source == content_v2.TASK_SOURCE,
        Task.status.not_in(('done', 'cancelled'))).order_by(Task.updated_at.desc(), Task.id.desc())))
    by_ref = {t.object_ref: t for t in reversed(tasks)}
    employees = {e.id: e.name for e in db.scalars(select(Employee).where(Employee.tenant_id == tenant))}
    skus = {s.id: s for s in products.catalog(db, user, '')}
    details = {d.sku_id: d for d in db.scalars(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id == tenant))}
    items = []; linked = set()
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)

    def enrich(item, task=None, updated=None):
        sku = skus.get(item['sku_id'])
        detail = details.get(item['sku_id'])
        item['sku_code'] = sku.code if sku else item.get('sku_code')
        item['photo_url'] = item.get('photo_url') or (detail.photo_url if detail else None)
        item.setdefault('next_step', item['stage'])
        item.update(task_id=task.id if task else None, assignee_id=task.assignee_id if task else None,
            assignee_name=employees.get(task.assignee_id) if task else None,
            due_at=utc(task.due_at).isoformat() if task and task.due_at else None,
            updated_at=utc(max((utc(t) for t in (updated, task.updated_at if task else None,
                detail.updated_at if detail else None, sku.updated_at if sku else None) if t), default=epoch)).isoformat())
        items.append(item)
        if task: linked.add(task.id)

    legacy_counts = Counter(c.get('legacy_task_ref') for c in cards)
    for c in cards:
        if source == 'design' and not any(any(code in issue['code'] for code in ('photo', 'image', 'infographic')) for issue in c.get('issues', [])):
            continue
        task = by_ref.get(c['task_ref']) or (by_ref.get(c.get('legacy_task_ref')) if legacy_counts[c.get('legacy_task_ref')] == 1 else None)
        issues = [dict(code=i['code'], text=i['title'] + (': ' + i['detail'] if i.get('detail') else ''),
                       severity=i.get('level', 'warning')) for i in c.get('issues', [])]
        if not c['photos'] and not any(i['code'] == 'no_photos' for i in issues):
            issues.append(dict(code='no_photos', text='Нет фото товара', severity='error'))
        if not c['description'] and not any(i['code'] == 'no_description' for i in issues):
            issues.append(dict(code='no_description', text='Нет описания', severity='error'))
        rating = (c.get('rating') or {}).get('value')
        enrich(dict(id=c['task_ref'], sku_id=c['sku_id'], sku_code=c.get('code'), photo_url=c.get('photo_url'),
            title=c['name'], provider=c['provider'], stage='photos' if any(any(code in i['code'] for code in ('photo', 'image', 'infographic')) for i in issues) else 'content' if not c['description'] else 'validation',
            status='waiting', issues=issues, rating=rating), task, datetime.fromisoformat(c['updated_at']) if c.get('updated_at') else None)
    # Read all local pending actions: paging happens after source merge; a hard
    # pre-limit here would silently hide old drafts from search and pagination.
    actions = db.scalars(select(MPAction).where(mp_actions.visible(user), MPAction.kind.in_(('card_create', 'card_update', 'card_media')),
        MPAction.status.not_in(('done', 'cancelled'))).order_by(MPAction.updated_at.desc(), MPAction.id.desc()))
    for action in actions:
        meta = action.payload.get('factory', action.payload.get('factory_followup', {})) or {}
        identity = meta.get('sku_id') or action.payload.get('sku_id') or (action.subject if action.subject in skus else None)
        sku = skus.get(identity)
        issues = [dict(code='validation', text=str(error), severity='error') for error in action.preview.get('validation_errors', [])]
        if action.error: issues.append(dict(code='p7_error', text=action.error, severity='error'))
        form = meta.get('form', {})
        if form and not form.get('photos'): issues.append(dict(code='no_photos', text='Нет фото товара', severity='error'))
        if form and not form.get('description'): issues.append(dict(code='no_description', text='Нет описания', severity='error'))
        task = by_ref.get('mp_action:' + action.id) or by_ref.get(action.id)
        enrich(dict(id=action.id, sku_id=identity if sku else None, title=sku.name if sku else 'Товар не сопоставлен',
            provider=action.provider, stage='validation' if action.preview.get('validation_errors') else 'confirmation' if action.status == 'draft' else 'status',
            status=action.status, action_id=action.id, version=action.version, issues=issues,
            next_step='photos' if action.preview.get('validation_errors') and any(i['code'] == 'no_photos' for i in issues) else
                'content' if action.preview.get('validation_errors') and any(i['code'] == 'no_description' for i in issues) else
                'validation' if action.preview.get('validation_errors') else 'confirmation' if action.status == 'draft' else 'status'), task, action.updated_at)
    for task in tasks:
        if task.id not in linked:
            enrich(dict(id='task:'+task.id, sku_id=None, title=task.title, provider=None,
                        stage='content', status=task.status, issues=[]), task)
    if source:
        refs = {c['task_ref'] for c in cards}
        items = [i for i in items if i['id'] in refs]
    available_assignees = {i['assignee_id']: i['assignee_name'] for i in items if i['assignee_id']}
    items = [i for i in items if (not stage or i['stage'] == stage) and (not provider or i['provider'] == provider)
        and (assignee is None or (not i['assignee_id'] if assignee == 'unassigned' else i['assignee_id'] == assignee))
        and (has_issues is None or bool(i['issues']) == has_issues)
        and (not q or q.casefold() in (i['title'] + ' ' + (i.get('sku_code') or '')).casefold())]
    settings = attention_rules.read(db, user)
    for row in items:
        row['attention'] = dd2_attention.content(settings, row)
    marked = [row for row in items if row['attention']]
    if only_attention:
        items = marked
    items.sort(key=lambda i: (i['updated_at'], i['id']), reverse=True)
    stages = {s: 0 for s in ('photos', 'content', 'validation', 'confirmation', 'status')}
    stages.update(Counter(i['stage'] for i in items))
    providers = {p: 0 for p in ('wb', 'ozon', 'ym')}
    providers.update(Counter(i['provider'] for i in items if i['provider']))
    total = len(items)
    window = [i for i in items if datetime.fromisoformat(i['updated_at']) <= as_of and (not mark or
        (datetime.fromisoformat(i['updated_at']), i['id']) < (mark.created_at, mark.identity))]
    selected = window if limit is None else window[:limit]
    last = selected[-1] if selected else None
    return dict(items=selected, reason=None if selected else 'нет данных: по выбранным условиям карточек нет', total=total,
        attention_total=sum(datetime.fromisoformat(row['updated_at']) <= as_of for row in marked),
        stage_counts=stages, provider_counts=providers,
        assignees=[dict(id=key, name=name or 'Нет данных об имени') for key, name in sorted(available_assignees.items())],
        next_cursor=paging.bookmark(digest, as_of, datetime.fromisoformat(last['updated_at']), last['id']) if limit is not None and len(window) > limit else None)
