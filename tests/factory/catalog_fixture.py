"""Synthetic identifiers in P7's documented response shapes, never live IDs.

WB: https://dev.wildberries.ru/openapi/item-management#tag/categoriesSubcategoriesAndCharacteristics
Ozon: https://docs.ozon.ru/api/seller/#tag/DescriptionCategory
YM: https://yandex.ru/dev/market/partner-api/doc/ru/reference/content/getCategoryContentParameters
"""
from sqlalchemy import select
from apps.api.mp_action_models import MPCategory, MPAttribute, MPAttributeValue
from apps.api.services import mp_catalog
from apps.api.services.audit import log


def install(db, user, provider, category_id='900001'):
    tenant = user['tenant_id']
    old = db.scalar(select(MPCategory).where(MPCategory.tenant_id == tenant, MPCategory.provider == provider,
                                            MPCategory.external_id == category_id))
    if old is not None and old.data.get('source') != 'fixture':
        return old  # Never overwrite a real downloaded dictionary.
    row = mp_catalog.upsert(db, MPCategory, tenant, provider, {'external_id': category_id}, {
        'name': 'Продукты питания · тестовый справочник', 'data': {'source': 'fixture',
            **({'description_category_id': int(category_id.split(':')[0]), 'type_id': int(category_id.split(':')[-1])} if provider == 'ozon' else {})}})
    db.flush()
    if provider == 'wb':
        payload = {'data': [{'charcID': 9001, 'name': 'Состав (fixture)', 'required': True, 'charcType': 1},
                            {'charcID': 9002, 'name': 'Масса нетто (fixture)', 'required': True, 'charcType': 4}]}
    elif provider == 'ozon':
        payload = {'result': [{'id': 9001, 'name': 'Состав (fixture)', 'is_required': True, 'type': 'String', 'dictionary_id': 0},
                              {'id': 9002, 'name': 'Вид продукта (fixture)', 'is_required': True, 'type': 'String', 'dictionary_id': 900}]}
    else:
        payload = {'result': {'parameters': [{'id': 9001, 'name': 'Состав (fixture)', 'required': True, 'type': 'TEXT'},
            {'id': 9002, 'name': 'Вид продукта (fixture)', 'required': True, 'type': 'ENUM', 'allowCustomValues': False,
             'values': [{'id': 9003, 'value': 'Продукты питания'}]}]}}
    mp_catalog.store_attributes(db, tenant, provider, row, payload)
    for attr in db.scalars(select(MPAttribute).where(MPAttribute.tenant_id == tenant, MPAttribute.provider == provider, MPAttribute.category_id == category_id)):
        attr.data = {**attr.data, 'source': 'fixture'}
        if attr.external_id == '9002' and provider in ('ozon', 'ym'):
            mp_catalog.upsert(db, MPAttributeValue, tenant, provider, {'category_id': category_id, 'attribute_id': '9002', 'external_id': '9003'}, {'value': 'Продукты питания'})
            attr.values_loaded = True
    log(db, user, 'factory.fixture_installed', {'provider': provider, 'category_id': category_id, 'source': 'fixture'})
    db.flush()
    return row
