"""Local price controls and readable product context. Never calls a connector."""
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, text
from ..models import SKU, Approval, ApprovalTemplate, Notification, now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer
from ..workspace_models import ProductPolicy, Review
from ..workspace_models import Employee
from ..workspace_v2_models import WorkspaceProductDetail
from ..change_models import PriceChange
from . import approval_gates as gates, approval_objects, change_reviews, product_names
from .audit import log
from . import marketplace_price_rules as price_rules, price_economics


def product(db, tenant, subject, payload, provider):
    identity = payload.get('sku_id') or (payload.get('factory') or {}).get('sku_id') or subject
    row = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.id == identity))
    offers = price_rules.linked_offers(db, tenant, provider, payload)
    if row is None:
        ids = {offer.sku_id for offer in offers if offer.sku_id}
        if len(ids) == 1: row = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.id == next(iter(ids))))
    if row and any(offer.sku_id and offer.sku_id != row.id for offer in offers):
        raise HTTPException(422, 'Предложение площадки связано с другим товаром')
    return row


def price_values(provider, kind, payload):
    try:
        raw = payload.get('action_price') if kind == 'promo_join' else payload.get('price')
        # Legacy WB drafts may carry the price only in their base price field.
        if raw is None and provider == 'wb': raw = payload.get('price')
        amount = Decimal(str(raw))
        before = (payload.get('price_before') if kind=='promo_join' else payload.get('before')) or payload.get('before') or {}
        baseline = Decimal(str(before.get('price', before.get('action_price', '0'))))
        if provider == 'wb':
            if kind == 'price': amount *= 1 - Decimal(str(payload.get('discount', 0))) / 100
            baseline *= 1 - Decimal(str(before.get('discount', 0))) / 100
        if not amount.is_finite() or amount <= 0 or not baseline.is_finite() or baseline < 0: raise ValueError()
        return amount.quantize(Decimal('.01')), baseline.quantize(Decimal('.01'))
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(422, 'Нужны новая цена и локальный снимок прежней цены') from None


def check_floor(db, sku, provider, kind, payload, seller, policy=None, *, at=None):
    floor = price_rules.effective_floor(db, sku.tenant_id, sku.id, provider, policy)
    buyer = None
    for offer in price_rules.linked_offers(db, sku.tenant_id, provider, payload):
        if offer.sku_id != sku.id:
            continue
        samples = price_rules.observations(db, offer, provider, at or now())
        if samples:
            _, observed_seller, observed_buyer = samples[0]
            estimate = (seller * min(1, observed_buyer / observed_seller)).quantize(price_rules.CENT)
            buyer = min(buyer, estimate) if buyer is not None else estimate
        if kind == 'promo_join':
            from . import marketplace_promo_rules
            terms = marketplace_promo_rules.offer_terms(db, offer, payload.get('promo_id'))
            if terms:
                promo_seller, promo_buyer = terms['seller'], terms['buyer']
                # WB's upload has no price parameter; the saved calendar determines it.
                if provider == 'wb':
                    if terms.get('captured_at') and (promo_seller is None or seller != promo_seller):
                        raise HTTPException(422, 'Для входа используйте цену акции из снимка WB')
                    seller = min(seller, promo_seller) if promo_seller is not None else seller
                if promo_buyer is not None:
                    buyer = min(buyer, promo_buyer) if buyer is not None else promo_buyer
    return price_rules.floor_issue(floor, seller, buyer)


def validate_price(db, user, provider, kind, subject, payload, *, lock=True):
    if kind not in ('price', 'promo_join'):
        return None, [], []
    if lock and db.get_bind().dialect.name == 'sqlite':
        db.execute(text('UPDATE skus SET id=id WHERE 0=1'))
    sku = product(db, user['tenant_id'], subject, payload, provider)
    if not sku:
        raise HTTPException(422, 'Укажите действующий товар для проверки ценовой политики')
    if lock:
        sku = db.scalar(select(SKU).where(SKU.id == sku.id, SKU.tenant_id == sku.tenant_id)
                        .with_for_update().execution_options(populate_existing=True))
    if not sku or sku.status in ('paused', 'archived'):
        raise HTTPException(422, 'Укажите действующий товар для проверки ценовой политики')
    query = select(ProductPolicy).where(ProductPolicy.tenant_id == sku.tenant_id, ProductPolicy.sku_id == sku.id)
    policy = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    amount, baseline = price_values(provider, kind, payload)
    if issue := check_floor(db, sku, provider, kind, payload, amount, policy):
        raise HTTPException(422, issue)
    if not policy:
        raise HTTPException(422, 'Нет данных: заполните ценовой коридор товара')
    errors, warnings = [], []
    if amount > policy.price_ceiling:
        errors.append('Цена вне коридора товара')
    step = change_reviews.percentage(baseline, amount)
    if step is None or step > policy.max_price_step_pct:
        warnings.append(f'Большой шаг цены: {step if step is not None else "нет прежней цены"}%; допустимо {policy.max_price_step_pct}%')
        errors.append('Шаг цены превышает допустимый предел товара')
    return sku, errors, warnings


def create_review(db, user, action, sku):
    """Freeze a PriceChange and its required route in the draft transaction."""
    amount, baseline = price_values(action.provider, action.kind, action.payload)
    snapshot, limits = change_reviews.source(db, sku.tenant_id, sku.id, action.provider, lock=True)
    binding = change_reviews.economics_binding(db, sku.tenant_id, sku.id, action.provider, amount,
        action.payload.get('economics_evidence_id'), True)
    if binding: snapshot = {**snapshot, 'economics_binding': binding}
    review = PriceChange(tenant_id=sku.tenant_id, title=f'Изменить цену: {sku.name}'[:200], sku_id=sku.id,
        system=action.provider, before={'price': str(baseline)}, after={'price': str(amount)},
        source_snapshot=snapshot, limits_snapshot=limits, baseline_amount=baseline, amount=amount,
        change_pct=change_reviews.percentage(baseline, amount), source_note='Ручной черновик P7', actor=user['id'],
        idempotency_key='mp-action:' + action.id, request_hash=sha256(action.id.encode()).hexdigest(),
        economics_evidence_id=action.payload.get('economics_evidence_id'))
    required = gates.requirements(db, sku.tenant_id, 'price_change', review)
    if not required['enabled']: return {}
    db.add(review); db.flush()
    template = db.scalar(select(ApprovalTemplate).where(ApprovalTemplate.tenant_id==sku.tenant_id,
        ApprovalTemplate.name=='Цены и акции P7'))
    if template is None:
        template=ApprovalTemplate(tenant_id=sku.tenant_id,name='Цены и акции P7',roles=required['required_roles'],mode=required['mode'])
        db.add(template);db.flush()
        log(db,user,'approval.route_created',{'id':template.id,'name':template.name,'roles':template.roles,'source':'mp_actions'})
    approval = Approval(id=str(uuid4()), tenant_id=sku.tenant_id, title=review.title, description='Проверка ручного изменения цены или акции',
        template_id=template.id,
        requester=user['id'], requester_roles=user['roles'], route=required['required_roles'], mode=required['mode'],
        object_type='price_change', object_id=review.id, object_version=review.version,
        snapshot=approval_objects.snapshot('price_change', review))
    db.add(approval); db.flush()
    gates.bind_approval(db, approval, required)
    for step, role in enumerate(approval.route if approval.mode == 'parallel' else approval.route[:1]):
        db.add(Notification(tenant_id=sku.tenant_id, kind='approval.waiting', object_ref=f'{approval.id}:{step}', role=role,
            title=review.title))
    log(db, user, 'change.preview_created', {'id': review.id, 'action_id': action.id, 'before': review.before, 'after': review.after})
    log(db, user, 'approval.created', {'id': approval.id, 'object_type': 'price_change', 'object_id': review.id, 'route': approval.route})
    return {'price_change_id': review.id, 'approval_id': approval.id}


FACT_RATES_WARNING = 'Ставки рассчитаны по фактам. Черновик доступен для сухого прогона.'


def calculated_margin_issue(db, sku, amount, rates, rule_margin, *, kind, payload):
    factor = 1
    if kind == 'price':
        from .offer_units import confirmed_factor
        factor = max((confirmed_factor(offer) or 1 for offer in
                      price_rules.linked_offers(db, sku.tenant_id, rates.provider, payload)
                      if offer.sku_id == sku.id), default=1)
    inputs = price_economics.resolved_inputs(rates, factor=factor)
    if inputs is None:
        return rates.reason
    policy = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == sku.tenant_id, ProductPolicy.sku_id == sku.id))
    margin = max(Decimal(rule_margin), policy.min_margin_pct if policy else 0)
    issue, cents = price_economics.margin_price(inputs, margin)
    if issue:
        return price_economics.REASONS[issue]
    if amount < Decimal(cents) / 100:
        return 'Цена ниже минимума по действующим ставкам экономики'
    return None


def confirm_price(db, user, action):
    sku, errors, warnings = validate_price(db, user, action.provider, action.kind, action.subject, action.payload)
    if sku is None: return
    if errors: raise HTTPException(422, {'message': 'Ценовая политика не допускает изменение', 'errors': errors, 'warnings': warnings})
    amount, baseline = price_values(action.provider, action.kind, action.payload)
    if token := action.preview.get('calculated_economics_token'):
        from ..connectors.autopilot import enabled
        if enabled(action.provider, action.kind, action.tenant_id):
            raise HTTPException(409, 'Для живой записи нужна действующая политика и её экономическое свидетельство')
        context = price_economics.RateContext(db, sku.tenant_id, now(), [sku], lock=True)
        rates = price_economics.resolve_rates(context, sku, action.provider)
        if rates.freeze_token != token:
            raise HTTPException(409, 'Ставки или себестоимость изменились. Создайте новый черновик')
        if issue := calculated_margin_issue(db, sku, amount, rates, action.preview['calculated_economics_margin'],
                                            kind=action.kind, payload=action.payload):
            raise HTTPException(422, issue)
    identity = action.preview.get('price_change_id')
    review = db.scalar(select(PriceChange).where(PriceChange.tenant_id == sku.tenant_id,
        PriceChange.id == identity).with_for_update()) if identity else None
    if review:
        if review.sku_id != sku.id or review.system != action.provider or review.amount != amount:
            raise HTTPException(409, 'Согласование не соответствует черновику')
        change_reviews.require_current(db, review)
        gates.consume_gate(db, user, 'price_change', review, 'mp_action.confirm:' + action.id)
    else:
        from types import SimpleNamespace
        change_reviews.economics_binding(db, sku.tenant_id, sku.id, action.provider, amount,
                                         action.payload.get('economics_evidence_id'), True)
        required = gates.requirements(db, sku.tenant_id, 'price_change', SimpleNamespace(amount=amount, baseline_amount=baseline))
        if required['enabled']: raise HTTPException(409, 'Политика требует согласования цены. Создайте новый черновик')


def display_product(db, tenant, subject, payload, provider, kind=None, *, with_photo=True, card_title=None):
    identity = payload.get('sku_id') or (payload.get('factory') or {}).get('sku_id')
    account_id = payload.get('account_id')
    source_id = payload.get('source_id') or subject
    cache=db.info.setdefault('f3_action_products',{})
    key = (tenant, provider, kind, subject, identity, account_id, source_id,
           payload.get('external_sku'), payload.get('offer_id'), with_photo, card_title)
    if key in cache: return cache[key]
    raw = {}
    offers = []
    if kind in ('review_reply', 'question_answer'):
        query = select(Fact, Offer).join(Account, (Account.id == Fact.account_id) & (Account.tenant_id == tenant)).outerjoin(
            Offer, (Offer.account_id == Fact.account_id) & (Offer.external_sku == Fact.external_sku) & (Offer.tenant_id == tenant)
        ).where(Fact.tenant_id == tenant, Account.provider == provider, Fact.source_id == source_id,
                Fact.kind == ('reviews' if kind == 'review_reply' else 'questions'))
        if account_id:
            query = query.where(Account.id == account_id)
        rows = db.execute(query.limit(2)).all()
        if len(rows) == 1:
            fact, offer = rows[0]
            raw = fact.raw
            if offer:
                offers = [offer]
        if not identity and not any(offer.sku_id for offer in offers) and len(rows) <= 1 and kind == 'review_reply':
            identity = db.scalar(select(Review.sku_id).where(Review.tenant_id == tenant,
                Review.channel.in_({'wb': ('WB',), 'ozon': ('Ozon',), 'ym': ('ЯМ', 'Яндекс Маркет')}.get(provider, ())),
                Review.source_id == source_id))
    else:
        offers = price_rules.linked_offers(db, tenant, provider, payload)
        if account_id:
            offers = [offer for offer in offers if offer.account_id == account_id]
    linked = {offer.sku_id for offer in offers if offer.sku_id}
    identity = identity or (next(iter(linked)) if len(linked) == 1 else subject)
    sku = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.id == identity))
    if not sku:
        card = payload.get('card') or raw
        fallback = product_names.fact_title(card)
        title = offers[0].name if len(offers) == 1 else None
        cache[key] = {'name': product_names.display(None, title, fallback, card_title), 'photo_url': None}
        return cache[key]
    if not with_photo:
        cache[key] = {'name': sku.name, 'photo_url': None}
        return cache[key]
    detail = db.scalar(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id == tenant, WorkspaceProductDetail.sku_id == sku.id))
    photo=detail.photo_url if detail else None
    if not photo:
        from .platform_factory import photo_urls, snapshots
        photos=photo_urls(provider,payload.get('card') or {})
        if not photos:
            local=db.info.setdefault('f3_photo_snapshots',{})
            if (tenant,sku.id) not in local:
                local[(tenant,sku.id)]=snapshots(db,{'tenant_id':tenant},sku)
            photos=[url for account,_,raw in local[(tenant,sku.id)] if raw
                    for url in photo_urls(account.provider,raw)]
        photo=next(iter(photos),None)
    cache[key]={'name':sku.name,'photo_url':photo}
    return cache[key]


def actor_name(db,tenant,identity):
    if not identity:return None
    if identity.startswith('system:'):return 'Автоматическое правило'
    cache=db.info.setdefault('f3_action_actors',{})
    key=(tenant,identity)
    if key not in cache:
        cache[key]=db.scalar(select(Employee.name).where(Employee.tenant_id==tenant,Employee.subject==identity).order_by(Employee.id).limit(1)) or 'Нет данных: имя участника'
    return cache[key]


def prepare_ads_minus(db, user, body):
    """Build the replacement from the last complete local get-minus response."""
    from ..connectors.mp_actions import clean, positive
    from ..connectors.http import ResponseError
    from ..marketplace_work_models import MarketplaceAccount, MarketplaceFact
    from .ads_search_capture import phrases
    from .marketplace_work import account_key

    payload = body.payload
    required = {'account_id', 'campaign_id', 'external_sku', 'phrases'}
    if (body.provider != 'wb' or set(payload) - {'remove_phrases'} != required
            or not isinstance(payload['account_id'], str)
            or not all(len(str(payload[key])) <= 19 and positive(payload[key]) for key in ('campaign_id', 'external_sku'))):
        raise HTTPException(422, 'Укажите кабинет, кампанию, SKU WB и новые минус-фразы.')
    account = db.scalar(select(MarketplaceAccount).where(MarketplaceAccount.id == payload['account_id'],
        MarketplaceAccount.tenant_id == user['tenant_id'], MarketplaceAccount.provider == 'wb'))
    if not account:
        raise HTTPException(404, 'Кабинет WB не найден')
    if account.account_key != account_key('wb'):
        raise HTTPException(409, 'Кабинет WB не подключён к текущему ключу')
    campaign, sku = (str(int(payload[key])) for key in ('campaign_id', 'external_sku'))
    snapshot = next((row for row in db.scalars(select(MarketplaceFact).where(
        MarketplaceFact.tenant_id == user['tenant_id'], MarketplaceFact.account_id == account.id,
        MarketplaceFact.kind == 'ads_cluster_list', MarketplaceFact.category == campaign,
        MarketplaceFact.external_sku == sku)) if 'minus' in row.raw), None)
    if snapshot is None:
        raise HTTPException(409, 'Сначала загрузите текущие минус-фразы в Синхронизациях.')
    try:
        new = phrases([term.strip() if isinstance(term, str) else term for term in payload['phrases']]) if isinstance(payload['phrases'], list) else phrases(None)
        removed = phrases(payload.get('remove_phrases', []))
    except ResponseError:
        raise HTTPException(422, 'Добавьте непустые минус-фразы.') from None
    if any(any(ord(char) < 32 for char in term) for term in new):
        raise HTTPException(422, 'Добавьте непустые минус-фразы без управляющих символов.')
    before = sorted(snapshot.raw['minus'])
    if set(removed) - set(before):
        raise HTTPException(409, 'Список минус-фраз изменился. Обновите данные кампании.')
    after = sorted((set(before) - set(removed)) | set(new))
    if before == after:
        raise HTTPException(422, 'Измените список минус-фраз перед сохранением.')
    if clean(after) != after:
        raise HTTPException(422, 'Минус-фразы не должны содержать учётные данные.')
    if len(after) > 1000:
        raise HTTPException(422, 'Итоговый список превышает лимит WB: 1000 фраз.')
    return body.model_copy(update={'subject': f'WB {campaign} · SKU {sku}', 'payload': {
        'account_id': account.id, 'campaign_id': campaign, 'external_sku': sku,
        'before': {'norm_queries': before}, 'norm_queries': after}})
