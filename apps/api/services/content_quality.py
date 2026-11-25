"""Manual category rules and explicit master-data comparisons; no marketplace certification."""
from decimal import Decimal, InvalidOperation
from fastapi import HTTPException
from sqlalchemy import select
from ..content_quality_models import ContentRequirement
from ..food_models import FoodSpecification
from ..models import SKU

FACT_SOURCES = {'name', 'category', 'brand', 'ean', 'food.ingredients', 'food.storage',
    'food.manufacturer_name', 'food.manufacturer_address', 'food.energy_kcal',
    'food.protein_g', 'food.fat_g', 'food.carbs_g', 'food.net_weight_g', 'food.shelf_life_days'}


def check_card(db, tenant, card, lock=False):
    sku_query = select(SKU).where(SKU.tenant_id == tenant, SKU.id == card.sku_id)
    sku = db.scalar(sku_query.with_for_update() if lock else sku_query)
    if sku is None:
        raise HTTPException(404, 'Товар карточки не найден')
    policy_query = select(ContentRequirement).where(ContentRequirement.tenant_id == tenant,
        ContentRequirement.channel == card.channel, ContentRequirement.category == sku.category)
    policy = db.scalar(policy_query.with_for_update() if lock else policy_query)
    food_query = select(FoodSpecification).where(FoodSpecification.tenant_id == tenant,
        FoodSpecification.sku_id == sku.id)
    food = db.scalar(food_query.with_for_update() if lock else food_query)
    return evaluate_card(card, sku, policy, food)


def evaluate_card(card, sku, policy, food):
    """Apply the same rules to preloaded card and master-data records."""
    issues = []
    def add(code, field, message):
        issues.append({'code': code, 'field': field, 'message': message})
    if len(card.title.strip()) < 3: add('empty_title', 'title', 'Название должно содержать минимум 3 символа')
    if len(card.description.strip()) < 3: add('empty_description', 'description', 'Описание должно содержать минимум 3 символа')
    if card.description.strip().casefold() == 'черновик описания': add('placeholder_description', 'description', 'Заполните описание товара перед согласованием')
    if sku.status == 'archived': add('sku_archived', 'sku', 'Архивный товар нельзя согласовать для публикации')
    facts = card.facts or {}
    verified, unverified = [], []
    if policy:
        if policy.require_active_sku and sku.status != 'active': add('sku_not_active', 'sku', 'Товар должен быть активным')
        for key in policy.required_attributes:
            if not facts.get(key, '').strip(): add('missing_attribute', key, 'Обязательный атрибут не заполнен')
        for key, allowed in policy.allowed_values.items():
            if key in facts and facts[key] not in allowed: add('value_not_allowed', key, 'Значение отсутствует в настроенном справочнике')
        for key, source in policy.fact_sources.items():
            if key not in facts:
                continue
            is_food = source.startswith('food.')
            source_row = food if is_food else sku
            value = getattr(source_row, source.removeprefix('food.'), None) if source_row else None
            if value is None or value == '' or (is_food and (not food.facts_confirmed or not food.source_note)):
                add('source_unconfirmed', key, 'В справочнике нет подтверждённого исходного факта')
                continue
            match = facts[key].strip() == str(value).strip()
            if isinstance(value, (Decimal, int)):
                try:
                    match = Decimal(facts[key]) == Decimal(str(value))
                except InvalidOperation:
                    match = False
            if not match: add('fact_mismatch', key, 'Значение отличается от подтверждённого справочника товара')
            else: verified.append(key)
        unverified = sorted(set(facts)-set(policy.fact_sources)-set(policy.allowed_values))
        for key in unverified:
            add('attribute_without_source', key, 'Для свойства не настроен источник факта или допустимые значения')
    else:
        unverified = sorted(facts)
    enforced = bool(policy and policy.enabled)
    return {'card_id': card.id, 'card_version': card.version, 'sku_version': sku.version,
        'food_version': food.version if food else None, 'channel': card.channel, 'category': sku.category,
        'policy_version': policy.version if policy else 0, 'policy_enabled': enforced,
        'source_note': policy.source_note if policy else None, 'issues': issues,
        'ready': not issues, 'blocks_approval': any(issue['code'] in {'empty_title','empty_description','placeholder_description','sku_archived'} for issue in issues) or enforced and bool(issues),
        'verified_attributes': verified, 'unverified_attributes': unverified,
        'validation_basis': 'manually_configured_category_rules', 'marketplace_api_validated': False,
        'legal_validation': False, 'published': False}


def require_ready(db, tenant, card):
    report = check_card(db, tenant, card, lock=True)
    if report['blocks_approval']:
        raise HTTPException(422, 'Карточка не прошла внутренние проверки: ' + '; '.join(
            issue['field'] + ': ' + issue['message'] for issue in report['issues']))
    return report
