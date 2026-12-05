"""Local category cache for P10. All network discovery is explicit and opt-in.

required_attributes/validate_card never perform network I/O. A missing or stale
cache returns a reason; it is never interpreted as an empty set of requirements.
"""
import asyncio
import os
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from sqlalchemy import select
from ..connectors.http import LocalLimiter, Method, SafeHTTPClient
from ..connectors.mp_actions import clean
from ..models import now
from ..mp_action_models import MPCategory, MPAttribute, MPAttributeValue, MPAction, MPActionLane
from .audit import log
from .marketplace_work import configured_tenant
from .mp_action_worker import provider_session, interval, reserve_request, extend_cooldown
from .pagination import utc


def required_attributes(provider, category, *, db, tenant):
    row = db.scalar(select(MPCategory).where(MPCategory.tenant_id == tenant, MPCategory.provider == provider, MPCategory.external_id == str(category)))
    if row is None or not row.attributes_loaded:
        return {'items': [], 'reason': 'Нет данных: справочник атрибутов категории ещё не загружен'}
    rows = db.scalars(select(MPAttribute).where(MPAttribute.tenant_id == tenant, MPAttribute.provider == provider,
        MPAttribute.category_id == str(category), MPAttribute.required.is_(True)).order_by(MPAttribute.external_id))
    return {'items': [{'id': r.external_id, 'name': r.name, 'data': r.data} for r in rows], 'reason': None}


def validate_card(provider, category, card, *, db, tenant):
    required = required_attributes(provider, category, db=db, tenant=tenant)
    if required['reason']:
        return {'valid': False, 'errors': [required['reason']]}
    attributes = card.get('attributes', card.get('characteristics', card.get('parameterValues', [])))
    if isinstance(attributes, list):
        values = {str(a.get('id', a.get('charcID', a.get('parameterId')))):
                  ({k: a[k] for k in ('value', 'valueId') if k in a} if provider == 'ym' else a.get('values', a.get('value')))
                  for a in attributes if isinstance(a, dict)}
    elif isinstance(attributes, dict):
        values = {str(k): v for k, v in attributes.items()}
    else:
        values = {}
    errors = ['Не заполнен обязательный атрибут: ' + a['name'] for a in required['items'] if values.get(a['id']) in (None, '', [])]
    # Text fields are optional for callers validating attributes alone (P7).
    # When supplied by P10 they must respect the marketplace content limits.
    title_limit, description_limit = {'wb': (60, 2000), 'ozon': (500, 6000), 'ym': (256, 6000)}[provider]
    for key, maximum in [('title' if provider == 'wb' else 'name', title_limit), ('description', description_limit)]:
        if key in card and (not isinstance(card[key], str) or not card[key].strip() or len(card[key]) > maximum):
            errors.append(f'Поле {key}: требуется текст до {maximum} символов')
    attributes = db.scalars(select(MPAttribute).where(MPAttribute.tenant_id == tenant, MPAttribute.provider == provider,
        MPAttribute.category_id == str(category)))
    for attribute in attributes:
        value = values.get(attribute.external_id)
        if value in (None, '', []):
            continue
        entries = value if isinstance(value, list) else [value]
        raw_type = 'numeric' if provider == 'wb' and attribute.data.get('charcType') == 4 else str(attribute.data.get('type', '')).lower()
        dictionary = bool(attribute.data.get('dictionary_id')) if provider == 'ozon' else raw_type == 'enum' and not attribute.data.get('allowCustomValues')
        allowed = None
        if dictionary:
            if not attribute.values_loaded:
                errors.append('Нет данных: словарь атрибута ещё не загружен: ' + attribute.name)
                continue
            allowed = set(db.scalars(select(MPAttributeValue.external_id).where(MPAttributeValue.tenant_id == tenant,
                MPAttributeValue.provider == provider, MPAttributeValue.category_id == str(category), MPAttributeValue.attribute_id == attribute.external_id)))
        for entry in entries:
            scalar = entry.get('value') if isinstance(entry, dict) else entry
            present = any(entry.get(k) not in (None, '', 0) for k in ('value', 'dictionary_value_id', 'valueId')) if isinstance(entry, dict) else scalar not in (None, '')
            if not present:
                errors.append('Пустое значение атрибута: ' + attribute.name)
                continue
            if raw_type in ('integer', 'decimal', 'numeric'):
                try:
                    number = Decimal(str(scalar))
                    if not number.is_finite() or raw_type == 'integer' and number % 1:
                        raise InvalidOperation
                except (InvalidOperation, ValueError):
                    errors.append('Нужно число в атрибуте: ' + attribute.name)
            if allowed is not None:
                identity = entry.get('dictionary_value_id', entry.get('valueId')) if isinstance(entry, dict) else entry
                if str(identity) not in allowed:
                    errors.append('Значение отсутствует в словаре атрибута: ' + attribute.name)
    return {'valid': not errors, 'errors': errors}


# WB publishes value dictionaries only for these characteristics.
WB_DIRECTORIES = {'Цвет': 'colors', 'Пол': 'kinds', 'Сезон': 'seasons', 'Страна производства': 'countries', 'Ставка НДС': 'vat'}
FAILED = 'Площадка не отдала справочник категории. Попробуйте позже или выберите другую категорию'


def enabled():
    return os.getenv('MP_CATALOG_SYNC_ENABLED', '').lower() == 'true'


def has_values(provider, raw):
    """Whether the marketplace keeps a list of allowed values for this attribute."""
    if provider == 'wb':
        return raw.get('name') in WB_DIRECTORIES
    if provider == 'ozon':
        return bool(raw.get('dictionary_id'))
    return str(raw.get('type', '')).upper() == 'ENUM'


def ym_values(parameter):
    return parameter.get('constraints', {}).get('enumValues', parameter.get('values', [])) if isinstance(parameter, dict) else []


def request_category(db, user, provider, category, *, values=False):
    """P10 requests lazy loading by category. Worker remains off by default."""
    from .mp_actions import access
    access(user, kind='card_create')
    row = db.scalar(select(MPCategory).where(MPCategory.tenant_id == user['tenant_id'], MPCategory.provider == provider, MPCategory.external_id == str(category)))
    if row is None:
        raise ValueError('Нет данных о категории')
    data = {k: v for k, v in row.data.items() if k not in ('attributes_reason', 'values_reason', 'failed_at')}
    row.data = {**data, 'refresh_requested': bool(data.get('refresh_requested')) or not row.attributes_loaded,
                'values_requested': bool(data.get('values_requested')) or bool(values)}
    log(db, user, 'mp_catalog.requested', {'provider': provider, 'category': str(category), 'values': values})
    db.commit()


def upsert(db, model, tenant, provider, keys, values):
    query = select(model).where(model.tenant_id == tenant, model.provider == provider,
                               *(getattr(model, k) == v for k, v in keys.items()))
    row = db.scalar(query)
    if row is None:
        row = model(tenant_id=tenant, provider=provider, **keys)
        db.add(row)
    for key, value in values.items():
        setattr(row, key, value)
    return row


def category_rows(provider, data):
    if provider == 'wb':
        raw = data.get('data')
        if not isinstance(raw, list):
            raise ValueError('Нет списка предметов WB')
        return [{'external_id': str(r['subjectID']), 'parent_id': str(r['parentID']), 'name': r['subjectName'], 'data': {}} for r in raw]
    raw = data.get('result')
    nodes = raw if provider == 'ozon' else [raw] if isinstance(raw, dict) else None
    if not isinstance(nodes, list):
        raise ValueError('Нет дерева категорий')
    result = []
    def visit(nodes, parent=None, category=None):
        for r in nodes:
            if provider == 'ozon':
                cat = r.get('description_category_id') or category
                identity = str(cat) + (':' + str(r['type_id']) if r.get('type_id') else '')
                name = r.get('type_name') or r.get('category_name')
                metadata = {'description_category_id': cat, 'type_id': r.get('type_id')}
            else:
                identity, name, metadata = str(r['id']), r['name'], {}
                cat = None
            result.append({'external_id': identity, 'parent_id': parent, 'name': name, 'data': metadata})
            visit(r.get('children', []), identity, cat)
    visit(nodes)
    return result


def spec(provider, stage, category=None, attribute=None, cursor=None):
    """Fixed documented reads, never caller-controlled paths."""
    cursor = cursor or {}
    if provider == 'wb':
        # https://dev.wildberries.ru/openapi/item-management#tag/categoriesSubcategoriesAndCharacteristics
        if stage == 'categories':
            return 'https://content-api.wildberries.ru', 'GET', '/content/v2/object/all', {'limit': 1000, 'offset': cursor.get('offset', 0)}
        if stage == 'attributes':
            if not str(category.external_id).isdigit(): raise ValueError('Неверный предмет WB')
            return 'https://content-api.wildberries.ru', 'GET', '/content/v2/object/charcs/' + category.external_id, {}
        directory = WB_DIRECTORIES.get(attribute.name)
        if directory is None:
            raise ValueError('WB не публикует универсальный словарь для этого атрибута')
        return 'https://content-api.wildberries.ru', 'GET', '/content/v2/directory/' + directory, {}
    if provider == 'ozon':
        # https://docs.ozon.ru/api/seller/#tag/DescriptionCategory
        body = {'language': 'DEFAULT'}
        if stage == 'categories':
            return 'https://api-seller.ozon.ru', 'POST', '/v1/description-category/tree', body
        body.update(description_category_id=category.data['description_category_id'], type_id=category.data.get('type_id', 0))
        if stage == 'attributes':
            return 'https://api-seller.ozon.ru', 'POST', '/v1/description-category/attribute', body
        body.update(attribute_id=int(attribute.external_id), last_value_id=cursor.get('last_value_id', 0), limit=1000)
        return 'https://api-seller.ozon.ru', 'POST', '/v1/description-category/attribute/values', body
    # https://yandex.ru/dev/market/partner-api/doc/ru/reference/categories/getCategoriesTree
    if stage == 'categories':
        return 'https://api.partner.market.yandex.ru', 'POST', '/v2/categories/tree', {}
    # https://yandex.ru/dev/market/partner-api/doc/ru/reference/content/getCategoryContentParameters
    if not str(category.external_id).isdigit(): raise ValueError('Неверная категория ЯМ')
    return 'https://api.partner.market.yandex.ru', 'POST', f'/v2/category/{category.external_id}/parameters', {}


async def fetch(provider, request, *, transport=None):
    host, verb, path, body = request
    if provider == 'wb':
        from ..connectors.marketplace_sales import wb_token
        headers = {'Authorization': wb_token()}
    elif provider == 'ozon':
        headers = {'Client-Id': os.getenv('OZON_CLIENT_ID', ''), 'Api-Key': os.getenv('OZON_API_KEY', '')}
    else:
        from ..connectors.yandex_market import credentials
        headers = {'Api-Key': credentials()}
    if not all(headers.values()):
        raise ValueError('Токен справочника не настроен')
    async def metadata(_): pass
    client = SafeHTTPClient(account_key=provider, base_url=host, headers=headers, limiter=LocalLimiter(0),
                            metadata_hook=metadata, transport=transport, attempts=1)
    try:
        return await client.request(Method(provider + '.mp_catalog', verb, path, 'catalog'), body)
    finally:
        await client.close()


def store_attributes(db, tenant, provider, category, data):
    raw = data.get('data') if provider == 'wb' else data.get('result')
    if provider == 'ym':
        raw = raw.get('parameters') if isinstance(raw, dict) else None
    if not isinstance(raw, list):
        raise ValueError('Нет списка атрибутов')
    for r in raw:
        identity = str(r.get('charcID') if provider == 'wb' else r.get('id'))
        # Free-text and numeric attributes have nothing to load; Yandex
        # Market sends the allowed values in this same answer.
        upsert(db, MPAttribute, tenant, provider, {'category_id': category.external_id, 'external_id': identity},
            {'name': r.get('name', ''), 'required': bool(r.get('required', r.get('is_required', False))), 'data': clean(r),
             'values_loaded': provider == 'ym' or not has_values(provider, r)})
        if provider == 'ym':
            for value in ym_values(r):
                put_value(db, tenant, provider, category, identity, value)
    category.attributes_loaded = True
    category.data = {**category.data, 'refresh_requested': False}


def put_value(db, tenant, provider, category, attribute_id, r):
    identity = str(r.get('id', r.get('value'))) if isinstance(r, dict) else str(r)
    value = str(r.get('value', r.get('name', ''))) if isinstance(r, dict) else str(r)
    upsert(db, MPAttributeValue, tenant, provider,
        {'category_id': category.external_id, 'attribute_id': attribute_id, 'external_id': identity}, {'value': value})


def store_values(db, tenant, provider, category, attribute, data):
    rows = data.get('data') if provider == 'wb' else data.get('result')
    if provider == 'ym':
        parameters = rows.get('parameters', []) if isinstance(rows, dict) else []
        rows = ym_values(next((r for r in parameters if str(r.get('id')) == attribute.external_id), {}))
    if not isinstance(rows, list):
        raise ValueError('Нет списка значений')
    for r in rows:
        put_value(db, tenant, provider, category, attribute.external_id, r)
    more = bool(data.get('has_next')) if provider == 'ozon' else False
    if more and not rows:
        raise ValueError('Курсор справочника не продвигается')
    attribute.values_loaded = not more
    return {'last_value_id': rows[-1]['id']} if more else {}


def tick(engine, *, transport=None, at=None):
    if not enabled():
        return {'status': 'disabled', 'external_requests': 0}
    tenant, at = configured_tenant(), at or now()
    results = {}
    for provider in ('wb', 'ozon', 'ym'):
        with provider_session(engine, provider) as db:
            if db is None:
                continue
            lane = db.get(MPActionLane, provider)
            if lane is None:
                lane = MPActionLane(provider=provider, catalog_cursor={})
                db.add(lane)
            if lane.next_at and utc(lane.next_at) > at or db.scalar(select(MPAction.id).where(MPAction.provider == provider, MPAction.status.in_(('confirmed', 'running'))).limit(1)):
                continue
            scope = (MPCategory.tenant_id == tenant, MPCategory.provider == provider)
            categories = list(db.scalars(select(MPCategory).where(*scope).order_by(MPCategory.external_id)))
            category = next((r for r in categories if r.data.get('refresh_requested')), None)
            attribute = None
            stage = 'attributes' if category else 'categories'
            if category is None:
                for candidate in categories:
                    if candidate.data.get('values_requested') and candidate.attributes_loaded:
                        attribute = db.scalar(select(MPAttribute).where(MPAttribute.tenant_id == tenant, MPAttribute.provider == provider,
                            MPAttribute.category_id == candidate.external_id, MPAttribute.values_loaded.is_(False)).order_by(MPAttribute.external_id).limit(1))
                        if attribute:
                            category, stage = candidate, 'values'
                            break
                if stage == 'categories' and lane.catalog_at and utc(lane.catalog_at) + timedelta(days=1) > at:
                    continue
            lane.next_at = at + timedelta(seconds=max(interval(provider, 'catalog'), 73 if provider == 'ym' else 1))
            try:
                if not reserve_request(db, provider, 'catalog', tenant, at):
                    db.rollback()
                    continue
                db.commit()
                scope_key = {'stage': stage, 'category': category.external_id if category else None,
                             'attribute': attribute.external_id if attribute else None}
                cursor = lane.catalog_cursor if all(lane.catalog_cursor.get(k) == v for k, v in scope_key.items()) else {}
                data = asyncio.run(fetch(provider, spec(provider, stage, category, attribute, cursor), transport=transport))
                if stage == 'categories':
                    rows = category_rows(provider, data)
                    for r in rows:
                        identity = r.pop('external_id')
                        old = next((c for c in categories if c.external_id == identity), None)
                        r['data'] = {**(old.data if old else {}), **r['data'], 'source': 'marketplace'}
                        upsert(db, MPCategory, tenant, provider, {'external_id': identity}, r)
                    if provider == 'wb' and len(rows) == 1000:
                        lane.catalog_cursor = {**scope_key, 'offset': cursor.get('offset', 0) + 1000}
                    else:
                        lane.catalog_cursor, lane.catalog_at = {}, at
                elif stage == 'attributes':
                    store_attributes(db, tenant, provider, category, data)
                    category.data = {**category.data, 'source': 'marketplace'}
                else:
                    after = store_values(db, tenant, provider, category, attribute, data)
                    lane.catalog_cursor = {**scope_key, **after} if after else {}
                log(db, {'id': 'system:mp-catalog', 'tenant_id': tenant}, 'mp_catalog.updated',
                    {'provider': provider, 'stage': stage, 'category': category.external_id if category else None})
                results[provider] = stage
            except Exception as error:
                db.rollback()
                lane = db.get(MPActionLane, provider)
                delay = getattr(error, 'retry_after', None)
                if delay:
                    lane.next_at = at + timedelta(seconds=max(delay, interval(provider, 'catalog')))
                    extend_cooldown(db, provider, tenant, lane.next_at)
                elif stage == 'categories':
                    # A tree that keeps failing is asked for again in an hour, not every cycle.
                    lane.next_at = at + timedelta(seconds=max(3600, interval(provider, 'catalog')))
                elif stage == 'attributes':
                    # Refused requests are surfaced, not repeated: the next request comes from a person.
                    category.data = {**category.data, 'refresh_requested': False, 'attributes_reason': FAILED, 'failed_at': at.isoformat()}
                else:
                    reason = 'Для этого атрибута нет документированного справочника значений' if isinstance(error, ValueError) else FAILED
                    category.data = {**category.data, 'values_requested': False, 'values_reason': reason, 'failed_at': at.isoformat()}
                log(db, {'id': 'system:mp-catalog', 'tenant_id': tenant}, 'mp_catalog.failed',
                    {'provider': provider, 'stage': stage, 'error': type(error).__name__})
                results[provider] = 'failed'
            db.commit()
    return results
