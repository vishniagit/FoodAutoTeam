"""Normalize confirmed quote terms to one target before comparing economics."""
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from ..ai_job_models import IdeaResearchRun
from ..committee_models import CommitteeCase, CommitteeSnapshot
from ..committee_schemas import CommitteeScenario
from ..security import permissions
from ..supplier_offer_models import SupplierOfferVersion
from ..supplier_research_models import SupplierResearchShortlist
from . import idea_market_research as ir23, supplier_idea_offers as service, supplier_offer_contracts as s
from .operations import money, unit_economics
from .supplier_research import can_read


def normalize_label(value):
    return ' '.join(value.casefold().replace('ё', 'е').split())


def quantity_factor(terms):
    if terms.price_unit == 'pack':
        return terms.units_per_pack
    return 1 if terms.price_unit == 'piece' else None


def validate_tier(tier, quantity):
    if tier.quantity is None or (tier.quantity_to is None and not tier.open_ended):
        return 'У тарифа нет подтверждённых границ'
    if tier.moq is None or tier.multiple is None:
        return 'В тарифе не указаны МОК или кратность'
    if quantity < tier.quantity or (tier.quantity_to is not None and quantity > tier.quantity_to):
        return 'Целевая партия вне тарифного диапазона'
    if quantity < tier.moq:
        return 'Целевая партия меньше МОК'
    if quantity % tier.multiple:
        return 'Целевая партия не соблюдает кратность заказа'
    return None


def normalize(target, terms, finance, *, today):
    e = s.SupplierQuoteEconomics()
    for value, expected, reason in (
        (terms.packing, target.packing, 'Фасовка отсутствует или отличается от целевой'),
        (terms.delivery_point, target.delivery_point, 'Точка поставки отсутствует или отличается от целевой'),
    ):
        if not value or normalize_label(value) != normalize_label(expected):
            e.reasons.append(reason)
    if not terms.valid_until or terms.valid_until < today:
        e.reasons.append('КП просрочено' if terms.valid_until else 'Не указан срок действия КП')
    factor = quantity_factor(terms)
    if factor is None:
        e.reasons.append('Не указана единица цены или количество штук в упаковке')
    elif target.units % factor:
        e.reasons.append('Целевая партия не делится на целые упаковки')
    else:
        e.order_units = target.units // factor

    if finance is None:
        e.reasons.append('Финансы ещё не подтвердили курс, НДС и состав затрат')
    else:
        e.currency, e.rate, e.rate_on, e.tax_version = finance.currency, finance.rate, finance.rate_on, finance.tax_version
    if e.order_units is None:
        return e
    eligible = []
    errors = []
    for tier in terms.tiers:
        if reason := validate_tier(tier, e.order_units):
            errors.append(reason)
        elif tier.unit_price is None or tier.currency is None:
            errors.append('У применимого тарифа нет цены или валюты')
        else:
            eligible.append(tier)
    if not eligible:
        e.reasons.extend(dict.fromkeys(errors or ['Нет тарифов на целевую партию']))
    elif len(eligible) > 1:
        e.reasons.append('Применимы несколько тарифов. Уточните границы предложения')
    elif finance and eligible[0].currency != finance.currency:
        e.reasons.append('Курс не подтверждён для валюты применимого тарифа')
    if e.reasons:
        return e

    base = eligible[0].unit_price * e.order_units * finance.rate
    vat = 1 + finance.vat_pct / 100
    if finance.price_includes_vat and target.vat == 'net':
        base /= vat
    elif not finance.price_includes_vat and target.vat == 'gross':
        base *= vat
    e._tco_parts = {'goods': base, **{key: cost.amount_rub for key in s.SupplierQuoteCosts.model_fields
                    if (cost := getattr(finance.costs, key)).treatment == 'add'}}
    extra = sum(e._tco_parts.values()) - base
    e.tco_batch = money(base + extra)
    e.tco_unit = money((base + extra) / target.units)
    return e


def ir23_report(db, brief):
    if not brief.market_research_ref:
        return None
    run = db.scalar(select(IdeaResearchRun).where(
        IdeaResearchRun.tenant_id == brief.tenant_id, IdeaResearchRun.id == brief.market_research_ref,
        IdeaResearchRun.idea_id == brief.idea_id, IdeaResearchRun.idea_version == brief.idea_version,
        IdeaResearchRun.status == 'done'))
    return run.report if run else None


def committee_snapshots(brief):
    return (select(CommitteeSnapshot).join(CommitteeCase, CommitteeCase.id == CommitteeSnapshot.case_id)
        .where(CommitteeCase.tenant_id == brief.tenant_id, CommitteeSnapshot.tenant_id == brief.tenant_id,
               CommitteeCase.idea_id == brief.idea_id, CommitteeSnapshot.idea_version == brief.idea_version)
        .order_by(CommitteeSnapshot.created_at.desc(), CommitteeSnapshot.id))


def margin_goal(db, idea, brief, rfqs):
    for rfq in rfqs:
        if rfq.idea_min_margin_pct is not None:
            return rfq.idea_min_margin_pct
    if idea.version == brief.idea_version:
        return idea.min_margin_pct
    for snapshot in db.scalars(committee_snapshots(brief)):
        value = (snapshot.content.get('idea_economics') or {}).get('min_margin_pct')
        if value is None:
            continue
        try:
            goal = Decimal(str(value))
        except InvalidOperation:
            continue
        if goal.is_finite() and 0 <= goal <= 100:
            return goal
    return None


def matched_scenarios(db, brief):
    snapshot = db.scalar(committee_snapshots(brief)
                         .where(CommitteeSnapshot.research_ref == brief.market_research_ref).limit(1))
    if not snapshot or not (snapshot.content.get('finance_review') or {}).get('confirmed'):
        return []
    return [CommitteeScenario.model_validate({k: raw[k] for k in CommitteeScenario.model_fields if k in raw})
            for raw in snapshot.content.get('scenarios', []) if raw.get('scenario') == 'base']


def add_benchmarks(e, finance, report, goal, scenarios):
    e.min_margin_pct = goal
    if goal is None:
        e.margin_goal_reason = 'Для версии идеи, к которой относится ТЗ, целевая маржа не сохранена'
    if e.tco_unit is None:
        return
    if not report:
        e.reasons.append('К ТЗ не привязан успешный отчёт IR23 этой версии идеи')
        return
    lines = (report.get('economics') or {}).get('lines') or []
    covered = set(ir23.PRODUCTION) | set(finance.replaces_ir23)
    replaced = [line for line in lines if line['kind'] in covered]
    remaining = [line for line in lines if line['kind'] not in covered]
    if replaced and all(line.get('amount_rub') is not None and line.get('percent_of_price') is None for line in replaced):
        e.ir23_unit = money(sum(Decimal(str(line['amount_rub'])) for line in replaced))
        e.delta_unit = money(e.tco_unit - e.ir23_unit)
    else:
        e.reasons.append('В IR23 нет сопоставимой суммы по замещаемым статьям')

    totals = ir23.totals(report)
    price = totals['price']
    if price and e.ir23_unit is not None and any(line['kind'] in ir23.PRODUCTION for line in replaced):
        revenue = Decimal(str(price))
        fixed = sum(Decimal(str(line['amount_rub'])) for line in remaining
                    if line.get('percent_of_price') is None and line.get('amount_rub') is not None)
        share = sum(Decimal(str(line['percent_of_price'])) for line in remaining if line.get('percent_of_price') is not None)
        e.margin_pct = Decimal(unit_economics(revenue, e.tco_unit + fixed, share)['margin_pct'])
        if goal is not None:
            e.margin_gap_pp = money(e.margin_pct - goal)
    else:
        e.reasons.append('Для маржи нет цены реализации или сопоставимой структуры затрат IR23')

    # Committee delivery is removed only when finance explicitly confirms the whole IR23 logistics line is covered.
    # Other/fulfillment have no exact counterpart in the committee scenario schema.
    if {'other', 'fulfillment'} & set(finance.replaces_ir23):
        if scenarios:
            e.reasons.append('Статьи покрытия не сопоставлены с моделью расходов комитета')
        return
    for scenario in scenarios:
        delivery = Decimal(0) if 'logistics' in finance.replaces_ir23 else scenario.delivery
        expenses = e.tco_unit + delivery + scenario.marketplace_fees + scenario.ads + scenario.returns + scenario.tax
        margin = Decimal(unit_economics(scenario.seller_revenue, expenses, Decimal(0))['margin_pct'])
        gap = money(margin - goal) if goal is not None else None
        e.channel_margins.append(s.SupplierQuoteChannelMargin(label=scenario.channel, margin_pct=margin, gap_pp=gap))


def comparison(db, user, identity):
    brief, idea = service.brief_and_idea(db, user, identity, comparison=True)
    direct = can_read(user) or {service.MANAGE, service.FINANCE} & permissions(user)
    snapshot = service.shortlist(db, brief) if direct else db.get(
        SupplierResearchShortlist, service.committee_shortlist(db, user, brief))
    private_finance = service.finance_visible(user)
    private_offer = private_finance or service.MANAGE in permissions(user)
    rfqs = service.list_rfqs(db, brief)
    target = s.SupplierQuoteTarget.model_validate(rfqs[0].target) if rfqs else None
    result = s.SupplierQuoteComparison(brief_id=brief.id, target=target, finance_visible=private_finance,
                          market_research_ref=brief.market_research_ref if private_finance else None, candidates=[])
    selected = {}
    for rfq in rfqs:
        if rfq.status != 'cancelled':
            selected.setdefault(rfq.candidate_id, rfq.id)
    offers = {}
    if selected:
        for offer in db.scalars(service.rows(SupplierOfferVersion, brief.tenant_id)
                .where(SupplierOfferVersion.idea_rfq_id.in_(selected.values()),
                       SupplierOfferVersion.status.in_(('confirmed', 'draft')))
                .order_by(SupplierOfferVersion.status, SupplierOfferVersion.revision.desc())):
            offers.setdefault(offer.idea_rfq_id, offer)

    report = ir23_report(db, brief) if private_finance else None
    scenarios = matched_scenarios(db, brief) if private_finance else []
    goal = margin_goal(db, idea, brief, rfqs) if private_finance else None
    for candidate in service.candidates(snapshot):
        offer = offers.get(selected.get(candidate.id))
        item = s.ComparableCandidate(candidate_id=candidate.id, name=candidate.name, status='missing', reason='КП ещё не получено')
        result.candidates.append(item)
        if not offer:
            continue
        item._offer_id = offer.id
        item.offer_revision = offer.revision
        if offer.status == 'draft':
            item.status, item.reason = 'draft', 'Закупщик ещё не подтвердил КП'
            continue
        from .supplier_selection import comparison_basis
        item.selection = comparison_basis(db, user, idea, offer)
        item.reason = None
        item.status = 'finance_confirmed' if offer.finance else 'confirmed'
        terms = s.QuoteTerms.model_validate(offer.terms)
        item.valid_until, item.lead_days, item.capacity_units = terms.valid_until, terms.lead_days, terms.capacity_units
        known_moqs = [tier.moq for tier in terms.tiers if tier.moq is not None]
        if known_moqs and (factor := quantity_factor(terms)) is not None:
            item.moq_units = min(known_moqs) * factor
        item.prepayment_pct = terms.prepayment_pct
        if private_offer:
            item.payment_terms, item.risks = terms.payment_terms, terms.risks
        if private_finance:
            finance = s.FinanceInputs.model_validate(offer.finance) if offer.finance else None
            item.economics = normalize(target, terms, finance, today=service.today())
            if finance is not None:
                add_benchmarks(item.economics, finance, report, goal, scenarios)
    return result
