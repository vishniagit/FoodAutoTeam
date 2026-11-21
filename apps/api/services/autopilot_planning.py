"""Deterministic decisions. This module performs no external operations."""
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from sqlalchemy import select, func
from ..models import SKU, now
from ..autopilot_schemas import Settings
from ..workspace_models import Review, ContentCard, Quote, Receipt, PurchaseOrder
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact
from ..discovery_models import DevelopmentDossier
from .autopilot_readiness import offer_state
from .marketplace_work import digest, instant
from .review_replies_v2 import templates, suggest
from .marketplace_data_policy import business_day


def decision(target, title, snapshot, payload=None, reason='ready', blocked=False, approval=False, amount='0'):
    return {'target_ref': target, 'title': title[:300], 'snapshot': snapshot, 'payload': payload or {},
            'reason': reason, 'blocked': blocked, 'approval': approval, 'amount': str(amount)}


def price(db, policy, sku, account, offer, state, settings, at=None):
    snapshot = state['snapshot']
    target = account.id + ':' + offer.external_sku if offer else account.id + ':' + sku.id
    if state['price_reasons']:
        return decision(target, 'Проверить цену: ' + sku.name, snapshot, reason=snapshot.get('economics_reason') or state['price_reasons'][0], blocked=True)
    fact = db.scalar(select(Fact).where(Fact.tenant_id == policy.tenant_id, Fact.account_id == account.id,
        Fact.kind == 'prices', Fact.external_sku == offer.external_sku))
    current, minimum = Decimal(state['current_price']), Decimal(state['minimum_price'])
    thresholds = snapshot['thresholds']
    required = max(minimum, Decimal(thresholds['price_floor']))
    # Profit strategy preserves an already feasible price; no race to the floor.
    if required <= current <= Decimal(thresholds['price_ceiling']):
        return decision(target, 'Цена соответствует ограничениям: ' + sku.name, snapshot, reason='price_unchanged')
    if account.provider == 'wb':
        sizes = (fact.raw or {}).get('sizes') or []
        discount = Decimal(str((fact.raw or {}).get('discount', 0)))
        if not sizes or len({str(s.get('price')) for s in sizes}) != 1 or not 0 <= discount < 100 or discount != discount.to_integral_value():
            return decision(target, 'Проверить размеры и скидку: ' + sku.name, snapshot, reason='price_shape_unsupported', blocked=True)
        base = Decimal(str(sizes[0]['price']))
        desired = (required / (1 - discount / 100)).quantize(Decimal('1'), rounding=ROUND_CEILING)
        achieved = desired * (1 - discount / 100)
        payload = {'external_sku': offer.external_sku, 'price': str(desired), 'discount': str(discount), 'before': str(base)}
    else:
        raw = (fact.raw or {}).get('price') or {}
        base = Decimal(str(raw.get('price') or current))
        # An active promotion is a separate pricing authority; never fight it.
        if base != current:
            return decision(target, 'Проверить акционную цену: ' + sku.name, snapshot, reason='promotion_controls_price', blocked=True)
        desired, achieved = required, required
        payload = {'external_sku': offer.external_sku, 'offer_id': offer.article, 'price': str(desired), 'before': str(base)}
        if not offer.article:
            return decision(target, 'Проверить артикул: ' + sku.name, snapshot, reason='offer_article_missing', blocked=True)
    if achieved > Decimal(thresholds['price_ceiling']):
        return decision(target, 'Цена выходит за пределы: ' + sku.name, snapshot, reason='margin_outside_limits', blocked=True)
    from .mp_action_safety import check_floor
    if issue := check_floor(db, sku, account.provider, 'price', payload, achieved, at=at):
        return decision(target, 'Проверить минимум: ' + sku.name, snapshot, reason=issue, blocked=True)
    step = abs(desired - base) * 100 / base if base else Decimal(100)
    exceeds = step > min(settings.max_step_pct, Decimal(thresholds['max_price_step_pct']))
    return decision(target, 'Изменить цену: ' + sku.name, snapshot, payload,
                    reason='price_step_exceeded' if exceeds else 'margin_below_target', approval=exceeds)


def purchase(db, policy, sku, settings, at):
    tenant = policy.tenant_id
    pending = db.scalar(select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant,
        PurchaseOrder.sku_id == sku.id, PurchaseOrder.status == 'draft').order_by(PurchaseOrder.created_at).limit(1))
    if pending:
        return decision(sku.id, 'Согласовать существующий заказ: ' + sku.name,
            {'sku_id': sku.id, 'sku_version': sku.version, 'order_id': pending.id, 'order_version': pending.version},
            reason='purchase_approval_pending', blocked=True)
    offers = list(db.scalars(select(Offer).join(Account, (Account.id == Offer.account_id) & (Account.tenant_id == Offer.tenant_id))
        .where(Offer.tenant_id == tenant, Offer.sku_id == sku.id, Account.provider.in_(('wb', 'ozon')))))
    states = []
    for offer in offers:
        account = db.scalar(select(Account).where(Account.tenant_id == tenant, Account.id == offer.account_id))
        states.append(offer_state(db, tenant, sku, account, offer, settings, at))
    snapshot = {'sku_id': sku.id, 'sku_version': sku.version, 'channels': [s['snapshot'] for s in states]}
    if not states or any(s['supply_reasons'] for s in states):
        reason = next((s['supply_reasons'][0] for s in states if s['supply_reasons']), 'mapping_unconfirmed')
        return decision(sku.id, 'Пополнение: ' + sku.name, snapshot, reason=reason, blocked=True)
    terms = states[0]['snapshot']['supplier']
    daily = sum((Decimal(s['daily']) * s['snapshot']['unit_factor'] for s in states), Decimal(0))
    available = sum(s['stock'] * s['snapshot']['unit_factor'] for s in states) + states[0]['snapshot']['own_available_internal_units']
    incoming = states[0]['snapshot']['incoming_internal_units']
    horizon = max(settings.target_stock_days, terms['lead_days'] + settings.safety_days)
    needed = int((daily * horizon - available - incoming).to_integral_value(rounding=ROUND_CEILING))
    if needed <= 0:
        return decision(sku.id, 'Запаса достаточно: ' + sku.name, snapshot, reason='stock_sufficient')
    quantity = max(terms['moq'], needed)
    pack = terms['pack_units']
    quantity = ((quantity + pack - 1) // pack) * pack
    shelf_days = int(states[0]['snapshot']['thresholds']['shelf_life_days'])
    if quantity > daily * max(0, shelf_days - settings.min_shelf_days) - available - incoming:
        return decision(sku.id, 'Проверить объём по сроку годности: ' + sku.name, snapshot,
                        {'quantity': quantity}, reason='shelf_life_capacity_exceeded', blocked=True)
    quote = db.scalar(select(Quote).where(Quote.tenant_id == tenant, Quote.sku_id == sku.id,
        Quote.supplier_id == terms['supplier_id']).order_by(Quote.created_at.desc(), Quote.id).limit(1))
    if not quote or not quote.source or (instant(at) - instant(quote.created_at)).days > 30:
        return decision(sku.id, 'Обновить КП: ' + sku.name, snapshot, reason='quote_unconfirmed', blocked=True)
    from .supplier_quote_page import quote_totals
    _, unit = quote_totals(quote)
    snapshot['quote'] = {'id': quote.id, 'unit_cost': str(unit), 'quantity': quote.quantity,
                         'source': quote.source, 'created_at': instant(quote.created_at).isoformat()}
    if unit is None or quantity != quote.quantity:
        return decision(sku.id, 'Запросить КП на рассчитанный объём: ' + sku.name, snapshot,
                        {'quantity': quantity}, reason='quote_quantity_mismatch', blocked=True)
    payload = {'supplier_id': terms['supplier_id'], 'quantity': quantity, 'unit_cost': str(unit),
               'expected_on': str(business_day(at) + timedelta(days=terms['lead_days']))}
    return decision(sku.id, 'Заказать ' + str(quantity) + ' шт.: ' + sku.name, snapshot, payload,
                    reason='stock_below_target', amount=(unit * quantity).quantize(Decimal('.01')))


def proposals(db, policy, at=None, limit=100, target_id=None, *, effective_rates=False):
    at = at or now()
    tenant = policy.tenant_id
    settings = Settings.model_validate(policy.settings)
    if policy.kind == 'development':
        query = select(DevelopmentDossier).where(DevelopmentDossier.tenant_id == tenant,
            DevelopmentDossier.id > policy.cursor, DevelopmentDossier.stage != 'launched')
        if settings.sku_ids:
            query = query.where(DevelopmentDossier.sku_id.in_(settings.sku_ids))
        rows = list(db.scalars(query.order_by(DevelopmentDossier.id).limit(limit)))
        from .development import blocker, evidence
        items = []
        for row in rows:
            facts = evidence(db, row)
            snapshot = {'dossier_id': row.id, 'version': row.version, 'stage': row.stage, 'source_hash': facts[-1]}
            items.append(decision(row.id, 'Следующий шаг: ' + row.title, snapshot,
                {'dossier_id': row.id}, reason='development_next_step'))
        return items, rows[-1].id if len(rows) == limit else ''
    if policy.kind == 'reply':
        query = select(Review).where(Review.tenant_id == tenant, Review.channel == {'wb': 'WB', 'ozon': 'Ozon'}[policy.provider],
            Review.id > policy.cursor, Review.status.in_(('new', 'draft', 'escalated')))
        if settings.sku_ids:
            query = query.where(Review.sku_id.in_(settings.sku_ids))
        if target_id:
            query = query.where(Review.id == target_id)
        rows = list(db.scalars(query.order_by(Review.id).limit(limit)))
        by_code = {t.code: t for t in templates(db, tenant)}
        items = []
        for row in rows:
            suggested = suggest(by_code, row.id, row.rating, row.text, row.safety_flag, '')
            text = row.draft or (suggested or {}).get('text') or ''
            snapshot = {'review_id': row.id, 'version': row.version, 'source_id': row.source_id,
                'sku_id': row.sku_id, 'rating': row.rating, 'safety_flag': row.safety_flag, 'text_hash': digest({'text': row.text}), 'reply': text}
            fact_query = select(Fact).join(Account, (Account.id == Fact.account_id) & (Account.tenant_id == Fact.tenant_id)).where(
                Fact.tenant_id == tenant, Fact.kind == 'reviews', Fact.source_id == row.source_id, Account.provider == policy.provider)
            if settings.account_ids:
                fact_query = fact_query.where(Fact.account_id.in_(settings.account_ids))
            sources = list(db.scalars(fact_query.limit(2)))
            fact = sources[0] if len(sources) == 1 else None
            snapshot['account_id'] = fact.account_id if fact else None
            from .review_replies_v2 import factual_reply
            safe = factual_reply(text)
            template = by_code.get(suggested['template']) if suggested else None
            auto_safe = bool(suggested and suggested['template'] in ('positive', 'positive_short') and
                             template and template.version == 0 and not row.draft)
            items.append(decision(row.id, 'Ответ покупателю', snapshot,
                {'review_id': row.id, 'source_id': row.source_id, 'text': text,
                 'rating': row.rating, 'text_hash': snapshot['text_hash']},
                reason='safety_review' if row.safety_flag else 'reply_claims_unverified' if not safe else 'review_source_missing' if not fact else 'reply_ready',
                blocked=row.safety_flag or not safe or not text or not fact,
                approval=not auto_safe or row.rating < 4 or '?' in row.text))
        return items, rows[-1].id if len(rows) == limit else ''
    query = select(SKU).where(SKU.tenant_id == tenant, SKU.status == 'active', SKU.id > policy.cursor)
    if settings.sku_ids:
        query = query.where(SKU.id.in_(settings.sku_ids))
    rows = list(db.scalars(query.order_by(SKU.id).limit(limit)))
    accounts = list(db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == policy.provider)))
    if settings.account_ids:
        accounts = [a for a in accounts if a.id in settings.account_ids]
    margin_context = None
    if effective_rates and policy.kind == 'price' and rows and accounts:
        from .price_economics import RateContext
        margin_context = RateContext(db, tenant, at, rows)
    items = []
    for sku in rows:
        if policy.kind == 'purchase':
            items.append(purchase(db, policy, sku, settings, at))
            continue
        if not accounts:
            items.append(decision(sku.id, sku.name, {'sku_id': sku.id, 'sku_version': sku.version}, reason='account_missing', blocked=True))
        for account in accounts:
            offers = list(db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.account_id == account.id, Offer.sku_id == sku.id)))
            for offer in offers or [None]:
                state = offer_state(db, tenant, sku, account, offer, settings, at, margin_context=margin_context)
                if policy.kind == 'price':
                    items.append(price(db, policy, sku, account, offer, state, settings, at))
                elif policy.kind in ('content', 'ads', 'shipment'):
                    from .autopilot_planning_extra import plan
                    items.extend(plan(db, policy, sku, account, offer, state, settings, at))
    return items, rows[-1].id if len(rows) == limit else ''
