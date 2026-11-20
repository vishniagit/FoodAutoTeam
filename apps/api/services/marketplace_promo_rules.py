"""Economics of item terms present in local promo calendar snapshots."""
from datetime import timezone
from decimal import ROUND_HALF_UP

from sqlalchemy import select

from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer
from ..models import SKU, now
from ..workspace_models import ProductPolicy
from . import marketplace_price_rules as prices, price_economics
from .promos_v2 import moment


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
    fact = db.scalar(select(Fact).where(Fact.tenant_id == offer.tenant_id, Fact.account_id == offer.account_id,
                                       Fact.kind == 'promos', Fact.source_id == str(promo_id)))
    return terms(fact).get(offer.external_sku) if fact else None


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
        if end and (end if end.tzinfo else end.replace(tzinfo=timezone.utc)) < at:
            continue
        result.append((fact, account))
    return result


def quote(db, account, sku, item, at):
    floor = prices.effective_floor(db, account.tenant_id, sku.id, account.provider) if sku else None
    issue = prices.floor_issue(floor, item['seller'], item['buyer'])
    if not sku or sku.status != 'active':
        return None, None, issue, 'Нет связи с действующим товаром'
    if item['seller'] is None or item['seller'] <= 0:
        return None, None, issue, 'Нет сохранённой цены акции'
    reason, inputs = prices.economics(db, account.tenant_id, sku.id, account.provider, at)
    if inputs is None:
        return None, None, issue, reason
    profit, percent = price_economics.margin_at_price(inputs, item['seller'])
    return profit.quantize(prices.CENT, rounding=ROUND_HALF_UP), percent, issue, None


def details(db, fact, account, at, by_external=None):
    if by_external is None:
        by_external = terms(fact)
    query = select(Offer, SKU).outerjoin(SKU, (SKU.id == Offer.sku_id) & (SKU.tenant_id == account.tenant_id)).where(
        Offer.tenant_id == account.tenant_id, Offer.account_id == account.id, Offer.external_sku.in_(by_external))
    linked = {offer.external_sku: (offer, sku) for offer, sku in db.execute(query)}
    for external, item in sorted(by_external.items()):
        offer, sku = linked.get(external, (None, None))
        yield offer, sku, item, quote(db, account, sku, item, at)


def overview(db, user, identity=None):
    from fastapi import HTTPException
    at = now()
    rows = [(fact, account) for fact, account in calendar(db, user['tenant_id'], at) if identity is None or fact.id == identity]
    if identity is not None and not rows:
        raise HTTPException(404, 'Акция не найдена')
    result = []
    for fact, account in rows:
        items = []
        if identity is not None:
            for _, sku, item, (profit, margin, floor, reason) in details(db, fact, account, at):
                items.append({'external_sku': item['external_sku'], 'sku_id': sku.id if sku else None,
                              'name': sku.name if sku else 'Товар не связан', 'joined': item['joined'],
                              'seller_price': item['seller'], 'buyer_price': item['buyer'], 'profit': profit,
                              'margin_pct': margin.quantize(prices.CENT, rounding=ROUND_HALF_UP) if margin is not None else None,
                              'reason': floor or reason})
        raw = fact.raw or {}
        result.append({'id': fact.id, 'provider': account.provider, 'name': raw.get('name') or fact.source_id,
                       'start': moment(raw.get('startDateTime')), 'end': moment(raw.get('endDateTime')),
                       'items_count': len(terms(fact)), 'items': items})
    return {'items': result}


def proposals(db, policy, settings, cursor, at, limit):
    from .autopilot_planning import decision
    result = []
    threshold = settings.min_margin_pct
    for fact, account in sorted(calendar(db, policy.tenant_id, at, policy.provider, settings.account_ids), key=lambda entry: entry[0].id):
        title = (fact.raw or {}).get('name') or fact.source_id
        if fact.id < cursor.split(':', 1)[0]:
            continue
        by_external = terms(fact)
        if not by_external:
            key = fact.id
            if key > cursor:
                if len(result) == limit:
                    return [item for _, item in result], result[-1][0]
                result.append((key, decision(key, title, {'promo': fact.id, 'revision': fact.revision},
                    reason='Нет данных: в календаре нет цен акции по SKU', blocked=True)))
            continue
        for index, (offer, sku, item, (_, margin, floor, reason)) in enumerate(details(db, fact, account, at, by_external)):
            key = f'{fact.id}:{index:010d}'
            if key <= cursor or settings.sku_ids and (not sku or sku.id not in settings.sku_ids):
                continue
            if len(result) == limit:
                return [item for _, item in result], result[-1][0]
            target = fact.id + ':' + item['external_sku']
            joined = item['joined']
            kind = 'promo_leave' if joined else 'promo_join'
            title_sku = f'{sku.name if sku else item["external_sku"]} · {title}'
            snapshot = {'promo': fact.id, 'revision': fact.revision, 'sku_id': sku.id if sku else None,
                        'margin_pct': str(margin) if margin is not None else None, 'floor_issue': floor}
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
