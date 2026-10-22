"""Versioned classification journal; never silently confirms incomplete profit."""
from decimal import Decimal
from zoneinfo import ZoneInfo
from sqlalchemy import select, func
from ..marketplace_work_models import MarketplaceFact as Fact, MarketplaceAccount as Account, MarketplaceOffer as Offer
from ..autopilot_models import AutopilotFinanceEntry as Entry, AutopilotPolicy as Policy
from ..models import now
from .marketplace_work import digest

# New WB entries carry their interpretation in both the key and source hash.
# Legacy immutable entries remain available in history, never current totals.
WB_MATH_VERSION = 'wb-settlement-v2'
WB_COMPONENT_PREFIX = 'wb2:'


def rubles(value, depth=0):
    if depth > 12:
        return False
    if isinstance(value, dict):
        return value.get('currency', 'RUB') == 'RUB' and all(rubles(v, depth+1) for v in value.values())
    if isinstance(value, list):
        return all(rubles(v, depth+1) for v in value)
    return True


def components(fact, provider):
    """Read the registered raw contract, not the empty normalized placeholders."""
    if fact.amount is not None:
        return [('registered', fact.external_sku, fact.category, fact.amount)]
    raw = fact.raw or {}
    if provider == 'ozon':
        total = raw.get('total_amount')
        if not isinstance(total, dict) or total.get('amount') in (None, '') or total.get('currency') != 'RUB' or not rubles(raw):
            return []
        from .money_v2 import ozon_operations
        try:
            amount, parts, _ = ozon_operations(raw)
            if not amount.is_finite() or amount != amount.quantize(Decimal('.01')) or any(not value.is_finite() or value != value.quantize(Decimal('.01')) for _, _, value in parts):
                return []
        except (ArithmeticError, ValueError, TypeError):
            return []
        return [(str(i), external, group, value) for i, (external, group, value) in enumerate(parts)] or [('total', '', 'other', amount)]
    if provider != 'wb' or str(raw.get('currency') or '').upper() != 'RUB':
        return []
    from .wb_finance_math import split, amount
    from ..connectors.http import ResponseError
    try:
        # Unsupported adjustments must block the same way as the WB report.
        if any(amount(raw, key) for key in ('installmentCofinancingAmount', 'paymentSchedule')):
            return []
        # Old statistics rows lack the authoritative settlement contract.
        if any(raw.get(key) for key in ('retailAmount', 'ppvzSalesCommission')) and 'forPay' not in raw:
            return []
        row = split(raw)
        parts = [('revenue', row['revenue']), *row['components'].items()]
        if any(value != value.quantize(Decimal('.01')) for _, value in parts):
            return []
        return [(WB_COMPONENT_PREFIX+key, row['external_sku'] or fact.external_sku,
                 'wb:v2:'+key, value) for key, value in parts if value]
    except (ResponseError, ArithmeticError, ValueError, TypeError):
        return []


def entries_for(fact, policy):
    mapped = []
    for key, external, category, amount in components(fact, policy.provider):
        article = policy.settings.get('finance_map', {}).get(category)
        if not article:
            return None
        mapped.append({'component_key': key, 'external_sku': external, 'article': article, 'amount': str(amount)})
    return mapped or None


def fact_snapshot(fact, article, configuration_version):
    return {'fact_id': fact.id, 'fact_revision': fact.revision, 'fact_hash': fact.payload_hash,
            'account_id': fact.account_id, 'external_sku': fact.external_sku, 'day': str(fact.day),
            'category': fact.category, 'amount': str(fact.amount) if fact.amount is not None else None,
            'article': article, 'configuration_version': configuration_version,
            'math_version': WB_MATH_VERSION}


def run(db, policy, at):
    from .autopilot import make_action
    from .autopilot_planning import decision
    from ..autopilot_schemas import Settings
    settings = Settings.model_validate(policy.settings)
    query = select(Fact).join(Account, (Account.id == Fact.account_id) & (Account.tenant_id == Fact.tenant_id)).where(
        Fact.tenant_id == policy.tenant_id, Account.provider == policy.provider, Fact.kind == 'finance', Fact.id > policy.cursor)
    if settings.account_ids:
        query = query.where(Fact.account_id.in_(settings.account_ids))
    if settings.sku_ids:
        query = query.join(Offer, (Offer.tenant_id == Fact.tenant_id) & (Offer.account_id == Fact.account_id) &
                           (Offer.external_sku == Fact.external_sku)).where(Offer.sku_id.in_(settings.sku_ids))
    rows = list(db.scalars(query.order_by(Fact.id).limit(100)))
    created = 0
    ready = False
    for fact in rows:
        entries = entries_for(fact, policy)
        ready = ready or bool(entries)
        snapshot = fact_snapshot(fact, None, policy.configuration_version)
        snapshot['entries'] = entries
        proposal = decision(fact.id, 'Классифицировать финансовую операцию', snapshot,
            {'fact_id': fact.id, 'entries': entries},
            reason='finance_ready' if entries else 'finance_category_unknown',
            blocked=not entries, approval=any(e['article'] == 'other' for e in entries or []))
        created += make_action(db, policy, proposal, at) is not None
    policy.cursor = rows[-1].id if len(rows) == 100 else ''
    if ready:
        day = str(at.astimezone(ZoneInfo('Europe/Moscow')).date())
        policy.observation_days = sorted(set((policy.observation_days or []) + [day]))[-90:]
    return {'scanned': len(rows), 'created': created, 'has_more': bool(policy.cursor)}


def apply(db, action):
    fact = db.scalar(select(Fact).where(Fact.tenant_id == action.tenant_id, Fact.id == action.payload['fact_id']).with_for_update())
    policy = db.scalar(select(Policy).where(Policy.tenant_id == action.tenant_id, Policy.id == action.policy_id))
    entries = entries_for(fact, policy) if fact and policy else None
    snapshot = {**fact_snapshot(fact, None, policy.configuration_version), 'entries': entries} if fact and policy else None
    if not fact or not entries or snapshot != action.source_snapshot:
        return {'state': 'blocked', 'reason': 'source_changed'}
    old = list(db.scalars(select(Entry).where(Entry.tenant_id == action.tenant_id, Entry.fact_id == fact.id,
        Entry.fact_revision == fact.revision, Entry.policy_version == policy.configuration_version,
        Entry.component_key.in_([part['component_key'] for part in entries]))))
    if len(old) == len(entries):
        return {'state': 'succeeded', 'entries': len(old), 'external_writes': 0}
    old_keys = {entry.component_key for entry in old}
    for part in entries:
        if part['component_key'] in old_keys:
            continue
        offer = db.scalar(select(Offer).where(Offer.tenant_id == action.tenant_id, Offer.account_id == fact.account_id,
            Offer.external_sku == part['external_sku'], Offer.confirmed_by.is_not(None)))
        entry = Entry(tenant_id=action.tenant_id, fact_id=fact.id, fact_revision=fact.revision,
            policy_id=action.policy_id, policy_version=policy.configuration_version, component_key=part['component_key'], account_id=fact.account_id,
            sku_id=offer.sku_id if offer else None, day=fact.day, article=part['article'],
            amount=Decimal(part['amount']), source_hash=digest(action.source_snapshot))
        db.add(entry)
    db.flush()
    return {'state': 'succeeded', 'entries': len(entries), 'external_writes': 0}


def report(db, tenant, since, until):
    # SQL-side exclusion keeps historic raw-WB classifications out of current
    # results without mutating append-only records. Registered facts and Ozon
    # keep their original contract and keys.
    current_contract = ((Fact.amount.is_not(None)) |
        (~select(Account.id).where(Account.tenant_id == Fact.tenant_id,
            Account.id == Fact.account_id, Account.provider == 'wb').exists()) |
        Entry.component_key.startswith(WB_COMPONENT_PREFIX))
    # Both source revisions and configuration versions must still match.
    query = select(Entry.article, func.sum(Entry.amount)).join(Fact,
        (Fact.tenant_id == Entry.tenant_id) & (Fact.id == Entry.fact_id) & (Fact.revision == Entry.fact_revision)).join(Policy,
        (Policy.tenant_id == Entry.tenant_id) & (Policy.id == Entry.policy_id) & (Policy.configuration_version == Entry.policy_version))\
        .where(Entry.tenant_id == tenant, Entry.day >= since, Entry.day <= until, current_contract).group_by(Entry.article)
    totals = {article: str(amount) for article, amount in db.execute(query)}
    mapped = select(Entry.fact_id).join(Policy, (Policy.tenant_id == Entry.tenant_id) &
        (Policy.id == Entry.policy_id) & (Policy.configuration_version == Entry.policy_version)).where(Entry.tenant_id == tenant,
        Entry.fact_id == Fact.id, Entry.fact_revision == Fact.revision, current_contract).exists()
    unresolved = db.scalar(select(func.count()).select_from(Fact).where(Fact.tenant_id == tenant,
        Fact.kind == 'finance', Fact.day >= since, Fact.day <= until, ~mapped))
    return {'since': str(since), 'until': str(until), 'articles': totals, 'unclassified': unresolved,
            'known_net': str(sum((Decimal(v) for v in totals.values()), Decimal(0))),
            'math_version': WB_MATH_VERSION, 'profit': None, 'profit_reason': 'Классификация операций не подтверждает полноту себестоимости, расходов и сверки периода',
            'as_of': now().isoformat()}
