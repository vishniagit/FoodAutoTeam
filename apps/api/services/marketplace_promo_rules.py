"""Economics of item terms present in local promo calendar snapshots."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import String, cast, func, or_, select

from ..autopilot_models import AutopilotPolicy
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer, MarketplacePromoItem as PromoItem, MarketplaceStream as Stream
from ..models import SKU, now
from ..security import permissions
from . import marketplace_price_rules as prices, price_economics, promo_capture
from .promos_v2 import moment

NO_SNAPSHOT = 'В снимке календаря нет цен акции по SKU.'


def term(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get('joined'), bool) or not raw.get('external_sku'):
        return None
    seller, buyer = (prices.positive_money(raw.get(key)) for key in ('seller_price', 'buyer_price'))
    return {'external_sku': str(raw['external_sku']), 'joined': raw['joined'],
            'seller': seller.quantize(prices.CENT) if seller else None,
            'buyer': buyer.quantize(prices.CENT) if buyer else None,
            'product_id': raw.get('product_id')}


def terms(fact):
    items = (fact.raw or {}).get('items')
    if not isinstance(items, list):
        return {}
    parsed = [row for raw in items if (row := term(raw))]
    counts = {}
    for item in parsed:
        key = item['external_sku']
        counts[key] = counts.get(key, 0) + 1
    return {item['external_sku']: item for item in parsed if counts[item['external_sku']] == 1}


def offer_terms(db, offer, promo_id):
    entry = next(((fact, account) for fact, account in calendar(db, offer.tenant_id, now(), accounts=[offer.account_id])
                  if fact.source_id == str(promo_id)), None)
    if not entry:
        return None
    fact, account = entry
    state = snapshot_state(db, fact, account)
    if not state:
        return terms(fact).get(offer.external_sku)
    if state.get('unavailable'):
        return None
    source_id = offer.external_sku
    if account.provider == 'ozon':
        current = prices.current_price(db, offer, 'ozon')
        source_id = offer.product_id or (str(current[0].raw.get('product_id') or '') if current else '') or source_id
    row = db.scalar(snapshot_query(fact, account).where(PromoItem.external_sku == source_id))
    return snapshot_term(row, offer) if row else None


def calendar(db, tenant, at, provider=None, accounts=()):
    result = []
    query = select(Fact, Account).join(Account, (Account.id == Fact.account_id) & (Account.tenant_id == tenant))
    query = query.where(Fact.tenant_id == tenant, Fact.kind == 'promos')
    if provider:
        query = query.where(Account.provider == provider)
    if accounts:
        query = query.where(Account.id.in_(accounts))
    for fact, account in db.execute(query.order_by(Fact.day, Fact.id)):
        raw = fact.raw or {}
        end = moment(raw.get('endDateTime') or raw.get('endDate'))
        if end and promo_capture.utc(end) < at:
            continue
        result.append((fact, account))
    return result


def quote(db, account, sku, item, at, *, context=None):
    floor = prices.effective_floor(db, account.tenant_id, sku.id, account.provider) if sku else None
    issue = prices.floor_issue(floor, item['seller'], item['buyer'])
    if not sku or sku.status != 'active':
        return None, None, issue, 'Нет связи с действующим товаром', None, None
    if item['seller'] is None or item['seller'] <= 0:
        return None, None, issue, 'Нет сохранённой цены акции в рублях', None, None
    context = context or price_economics.RateContext(db, account.tenant_id, at, [sku])
    rates = price_economics.resolve_rates(context, sku, account.provider)
    inputs = price_economics.resolved_inputs(rates)
    if inputs is None:
        return None, None, issue, rates.reason, None, rates
    profit, percent = price_economics.margin_at_price(inputs, item['seller'])
    return profit.quantize(prices.CENT, rounding=ROUND_HALF_UP), percent, issue, None, inputs, rates


def snapshot_state(db, fact, account, *, streams=None):
    stream = streams.get(account.id) if streams is not None else db.scalar(select(Stream).where(
        Stream.tenant_id == account.tenant_id, Stream.account_id == account.id, Stream.kind == 'promo_items'))
    return promo_capture.promo_state(stream, fact)


def snapshot_query(fact, account):
    start, end = promo_capture.dates(fact.raw or {})
    return select(PromoItem).where(*promo_capture.item_scope(account, fact.source_id),
                                  PromoItem.starts_at == start, PromoItem.ends_at == end,
                                  PromoItem.promo_type == str((fact.raw or {}).get('type') or '')[:60])


def snapshot_term(row, offer):
    maximum, currency = promo_capture.ozon_money(row.raw, 'max_action_price') if row.provider == 'ozon' else (None, None)
    seller = row.plan_price if row.currency == 'RUB' and row.plan_price else None
    use_maximum = row.provider == 'ozon' and not row.in_action and row.plan_price in (None, 0) and (
        currency == 'RUB' and row.currency in (None, 'RUB') and maximum is not None and maximum > 0)
    return {'external_sku': offer.external_sku if offer else row.external_sku, 'source_sku': row.external_sku,
            'joined': row.in_action, 'seller': maximum if use_maximum else seller,
            'price_source': 'max_action_price' if use_maximum else None,
            'buyer': None, 'product_id': row.external_sku if row.provider == 'ozon' else None,
            'currency': row.currency, 'action_price': row.plan_price,
            'plan_discount': row.plan_discount, 'max_action_price': maximum if row.currency == currency else None,
            'captured_at': promo_capture.utc(row.captured_at)}


def linked_skus(db, account, identities, *, snapshot=False):
    query = select(Offer, SKU).outerjoin(SKU, (SKU.id == Offer.sku_id) & (SKU.tenant_id == account.tenant_id)).where(
        Offer.tenant_id == account.tenant_id, Offer.account_id == account.id)
    if account.provider != 'ozon' or not snapshot:
        return {offer.external_sku: (offer, sku) for offer, sku in db.execute(query.where(Offer.external_sku.in_(identities)))}

    # The promo API uses Ozon product_id. Existing price facts provide the mapping
    # until the next catalog capture populates marketplace_offers.product_id.
    choices = defaultdict(list)
    fallbacks = {}
    for offer, sku in db.execute(query.where(or_(Offer.product_id.in_(identities), Offer.external_sku.in_(identities)))):
        if offer.product_id in identities:
            choices[offer.product_id].append((offer, sku))
        if not offer.product_id:
            fallbacks[offer.external_sku] = (offer, sku)
    wanted = set(identities) - choices.keys()
    if wanted:
        product_id = cast(Fact.raw['product_id'].as_string(), String)
        prices_query = query.join(Fact, (Fact.tenant_id == Offer.tenant_id) & (Fact.account_id == Offer.account_id)
                                  & (Fact.external_sku == Offer.external_sku))
        for offer, sku, identity in db.execute(prices_query.where(Fact.kind == 'prices', product_id.in_(wanted),
                                                                  Offer.product_id.is_(None)).add_columns(product_id)):
            choices[identity].append((offer, sku))
    for identity, matches in choices.items():
        mapped = {sku.id for _, sku in matches if sku}
        if len(mapped) > 1:
            fallbacks.pop(identity, None)
        else:
            fallbacks[identity] = min(matches, key=lambda pair: (not bool(pair[1]), not bool(pair[0].confirmed_by), pair[0].external_sku))
    return fallbacks


def page(db, fact, account, state, offset=0, limit=None, *, after=None):
    if state.get('unavailable'):
        return []
    if state:
        query = snapshot_query(fact, account)
        if after is not None:
            query = query.where(PromoItem.external_sku > after)
        rows = list(db.scalars(query.order_by(PromoItem.external_sku).offset(offset).limit(limit)))
        linked = linked_skus(db, account, [row.external_sku for row in rows], snapshot=True)
        return [(offer, sku, snapshot_term(row, offer)) for row in rows
                for offer, sku in [linked.get(row.external_sku, (None, None))]]
    rows = sorted(terms(fact).items())[offset:offset + limit if limit is not None else None]
    linked = linked_skus(db, account, [identity for identity, _ in rows])
    return [(*linked.get(identity, (None, None)), item) for identity, item in rows]


def threshold_for(rule, account, sku):
    if rule is None:
        return None
    settings = rule.settings
    if settings.get('account_ids') and account.id not in settings['account_ids']:
        return None
    if settings.get('sku_ids') and (not sku or sku.id not in settings['sku_ids']):
        return None
    target = settings.get('min_margin_pct')
    return Decimal(target) if target is not None else None


def attention(margin, threshold):
    if margin is None or threshold is None or margin >= threshold:
        return None
    return {'level': 'serious', 'rule': 'profit', 'threshold': threshold, 'actual': margin,
            'text': f'Маржа ниже порога правила ({threshold:.1f} %)'.replace('.', ',')}


def missing_reason(account, fact, state, count):
    if state.get('unavailable'):
        return 'WB сообщил, что акция завершилась или недоступна.'
    if account.provider == 'wb' and (fact.raw or {}).get('type') == 'auto':
        return 'WB не передаёт состав автоакций этим методом.'
    if state and not count:
        if state.get('joined_at') and state.get('candidates_at'):
            return 'В обеих выборках площадки нет SKU.'
        return 'В загруженной части акции пока нет SKU.'
    return NO_SNAPSHOT if not count else None


def proposal_rows(db, fact, account, state, cursor):
    if not state:
        for index, row in enumerate(page(db, fact, account, state)):
            yield f'{fact.id}:{index:010d}', row
        return
    prefix = fact.id + ':sku:'
    after = cursor.removeprefix(prefix) if cursor.startswith(prefix) else None
    while batch := page(db, fact, account, state, limit=100, after=after):
        for row in batch:
            after = row[2]['source_sku']
            yield prefix + after, row


def overview(db, user, identity=None, offset=0, limit=None):
    from fastapi import HTTPException
    at = now()
    rows = [(fact, account) for fact, account in calendar(db, user['tenant_id'], at) if identity is None or fact.id == identity]
    if identity is not None and not rows:
        raise HTTPException(404, 'Акция не найдена')
    tenant = user['tenant_id']
    financial = 'finance.read' in permissions(user)
    streams = {stream.account_id: stream for stream in db.scalars(select(Stream).where(
        Stream.tenant_id == tenant, Stream.kind == 'promo_items', Stream.account_id.in_([account.id for _, account in rows])))}
    rules = {rule.provider: rule for rule in db.scalars(select(AutopilotPolicy).where(
        AutopilotPolicy.tenant_id == tenant, AutopilotPolicy.kind == 'promo', AutopilotPolicy.mode != 'disabled'))} if financial and identity else {}
    result = []
    for fact, account in rows:
        state = snapshot_state(db, fact, account, streams=streams)
        count = (0 if state.get('unavailable') else db.scalar(select(func.count()).select_from(snapshot_query(fact, account).subquery()))
                 if state else len(terms(fact)))
        items = []
        if identity is not None:
            batch = list(page(db, fact, account, state, offset, limit))
            context = price_economics.RateContext(db, tenant, at, [sku for _, sku, _ in batch if sku]) if financial else None
            for _, sku, item in batch:
                profit, margin, floor, reason, _, rates = quote(db, account, sku, item, at, context=context) if financial else (None,) * 6
                items.append({'external_sku': item['external_sku'], 'sku_id': sku.id if sku else None,
                              'source_sku': item.get('source_sku', item['external_sku']),
                              'name': sku.name if sku else 'Товар не связан', 'joined': item['joined'],
                              'seller_price': item['seller'] if financial else None,
                              'buyer_price': item['buyer'] if financial else None, 'profit': profit,
                              'action_price': item.get('action_price', item['seller']) if financial else None,
                              'plan_discount': item.get('plan_discount'), 'currency': item.get('currency', 'RUB') if financial else None,
                              'max_action_price': item.get('max_action_price') if financial else None,
                              'captured_at': item.get('captured_at'),
                              'attention': attention(margin, threshold_for(rules.get(account.provider), account, sku)),
                              'margin_pct': margin.quantize(prices.CENT, rounding=ROUND_HALF_UP) if margin is not None else None,
                              'price_source': item.get('price_source') if financial else None,
                              'economics_source': rates.source if rates else None,
                              'cost_source': rates.cost.source if rates and rates.cost else None,
                              'reason': '; '.join(filter(None, (reason, floor))) or None})
        raw = fact.raw or {}
        result.append({'id': fact.id, 'provider': account.provider, 'name': raw.get('name') or fact.source_id,
                       'start': moment(raw.get('startDateTime')), 'end': moment(raw.get('endDateTime')),
                       'joined_at': moment(state.get('joined_at')), 'candidates_at': moment(state.get('candidates_at')),
                       'items_count': count, 'items': items, 'reason': missing_reason(account, fact, state, count)})
    return {'items': result, 'financial': financial}


def proposals(db, policy, settings, cursor, at, limit):
    from .autopilot_planning import decision
    result = []
    threshold = settings.min_margin_pct
    context = price_economics.RateContext(db, policy.tenant_id, at)
    for fact, account in sorted(calendar(db, policy.tenant_id, at, policy.provider, settings.account_ids), key=lambda entry: entry[0].id):
        title = (fact.raw or {}).get('name') or fact.source_id
        if fact.id < cursor.split(':', 1)[0]:
            continue
        state = snapshot_state(db, fact, account)
        if state.get('unavailable') or not state and not terms(fact):
            key = fact.id
            if key > cursor:
                if len(result) == limit:
                    return [item for _, item in result], result[-1][0]
                result.append((key, decision(key, title, {'promo': fact.id, 'revision': fact.revision},
                    reason=missing_reason(account, fact, state, 0), blocked=True)))
            continue
        for key, (offer, sku, item) in proposal_rows(db, fact, account, state, cursor):
            if key <= cursor or settings.sku_ids and (not sku or sku.id not in settings.sku_ids):
                continue
            if len(result) == limit:
                return [item for _, item in result], result[-1][0]
            joined = item['joined']
            kind = 'promo_leave' if joined else 'promo_join'
            title_sku = f'{sku.name if sku else item["external_sku"]} · {title}'
            if sku and sku.id not in context.costs_loaded:
                context.load([sku])
            _, margin, floor, reason, _, rates = quote(db, account, sku, item, at, context=context)
            snapshot = {'sku_id': sku.id if sku else None, 'margin_pct': str(margin) if margin is not None else None,
                        'floor_issue': floor, 'price_source': item.get('price_source'),
                        'economics_source': rates.source.model_dump(mode='json') if rates and rates.source else None,
                        'economics_token': rates.freeze_token if rates else None}
            if item.get('captured_at'):
                # A new capture of the same terms must not produce a duplicate draft.
                target = f'{account.id}:{fact.source_id}:{item["source_sku"]}'
                snapshot.update(starts_at=state['starts_at'], ends_at=state['ends_at'])
            else:
                target = f'{fact.id}:{item["external_sku"]}'
                snapshot.update(promo=fact.id, revision=fact.revision)
            payload = {}
            should_leave = joined and (floor is not None or margin is not None and margin < threshold)
            if not should_leave and not reason:
                reason = floor or ('Маржа ниже порога правила' if margin < threshold else 'Товар уже участвует' if joined else None)
            if (should_leave or not reason) and offer and sku:
                current = prices.current_price(db, offer, account.provider)
                if current or should_leave:
                    payload = {'sku_id': sku.id, 'offer_id': offer.article, 'external_sku': offer.external_sku,
                               'promo_id': fact.source_id, 'promo_type': (fact.raw or {}).get('type'),
                               'before': {'joined': joined}}
                    if current:
                        current_fact, base, discount, seller = current
                        payload.update(price=format(base, '.2f'), price_before={'price': format(base, '.2f'), 'discount': discount})
                        if account.provider == 'ozon':
                            payload['product_id'] = item['product_id'] or (current_fact.raw or {}).get('product_id')
                    elif account.provider == 'ozon':
                        payload['product_id'] = item['product_id']
                    if account.provider == 'ym':
                        payload['business_id'] = account.account_key
                    if item['seller'] is not None:
                        payload['action_price'] = format(item['seller'], '.2f')
                        if account.provider == 'ym' and item['seller'] % 1 == 0:
                            payload['action_price'] = str(int(item['seller']))
                    if account.provider == 'ym' and current and base % 1 == 0:
                        payload['price'] = str(int(base))
                    reason = None
                else:
                    reason = 'Нет данных: нужна действующая цена продавца'
            result.append((key, {**decision(target, title_sku, snapshot, payload, reason=reason or 'Маржа акции рассчитана',
                blocked=not payload), 'action_kind': kind,
                'display_before': {'joined': joined, 'action_price': str(item['seller']) if item['seller'] else None},
                'display_after': {'joined': not joined, 'margin_pct': str(margin.quantize(prices.CENT)) if margin is not None else None},
                'explanation': floor or ('Маржа ниже порога правила' if should_leave else 'Маржа не ниже порога правила')}))
    return [item for _, item in result], ''
