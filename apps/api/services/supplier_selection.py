"""Select a supplier and transfer the source evidence in the caller's transaction."""
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import and_, select

from ..committee_launch_models import LaunchPlan
from ..committee_models import CommitteeCase, CommitteeCondition, CommitteeDecision, CommitteeItem, CommitteeMeeting, CommitteeSnapshot
from ..discovery_models import DiscoveryCandidate, ManufacturerProfile
from ..food_models import FoodSpecification
from ..models import SKU, Task
from ..rfq_models import RFQRequest
from ..sample_models import SupplierSample
from ..sku_launch_models import SKULaunchRequest
from ..supplier_offer_models import SupplierIdeaRFQ, SupplierOfferVersion
from ..supplier_research_models import SupplierCandidateEvidence, SupplierResearchBrief
from ..supplier_selection_models import SupplierSampleSourcing, SupplierSelectionCommand, SupplierSelectionDecision
from ..supplier_sku_models import SupplierSKUCondition
from ..workspace_models import Idea, Quote, Supplier
from . import committee_launch as launch, discovery, platform_tasks, rfq, supplier_idea_offers as offers
from . import supplier_offer_comparison as compare, supplier_offer_contracts as terms_schema
from . import supplier_research as research, supplier_selection_contracts as s, supplier_sku_conditions as bindings
from .audit import log
from .committee_common import rows, staff
from .operations import claim
from .sku_launch import digest
from .supplier_quote_page import quote_totals
from .task_visibility import COMMITTEE_LAUNCH_SOURCE_PREFIX

BLOCKED = {'blocked', 'rejected'}
REVIEW_KIND = 'pp3_new_decision'


class CommitteeSelectionRejected(HTTPException):
    """The endpoint commits the secretary task and rejection receipt only."""

    def __init__(self, reasons):
        super().__init__(422, {'message': 'Условия комитета требуют нового решения', 'reasons': reasons})


@dataclass
class Source:
    offer: SupplierOfferVersion
    rfq: SupplierIdeaRFQ
    brief: SupplierResearchBrief
    candidate: DiscoveryCandidate
    idea: Idea
    plan: LaunchPlan | None
    sku: SKU | None
    decision: CommitteeDecision | None
    terms: terms_schema.QuoteTerms
    target: terms_schema.SupplierQuoteTarget
    finance: terms_schema.FinanceInputs | None

    @property
    def tenant(self):
        return self.idea.tenant_id

    @property
    def scope_id(self):
        return self.plan.id if self.plan else self.idea.id


def registration_numbers(db, tenant, supplier_ids):
    """Read locally registered identifiers for the specified suppliers."""
    profiles = db.execute(select(ManufacturerProfile.supplier_id, ManufacturerProfile.details).where(
        ManufacturerProfile.tenant_id == tenant, ManufacturerProfile.supplier_id.in_(supplier_ids)))
    return {identity: ''.join(str((details or {}).get('legal_id') or '').split()) for identity, details in profiles}


def source(db, user, offer_id, *, lock=False):
    tenant = user['tenant_id']
    # PP2 edits use the same tenant lock. Lock SKU before the launch plan,
    # matching purchase approval's order.
    if lock:
        research.lock_tenant(db, tenant)
    offer = research.row(db, SupplierOfferVersion, tenant, offer_id)
    header = research.row(db, SupplierIdeaRFQ, tenant, offer.idea_rfq_id)
    brief = research.row(db, SupplierResearchBrief, tenant, header.brief_id)
    idea = research.row(db, Idea, tenant, brief.idea_id)
    candidate = research.row(db, DiscoveryCandidate, tenant, offer.candidate_id)
    request = db.scalar(rows(SKULaunchRequest, tenant).where(
        SKULaunchRequest.idea_id == idea.id, SKULaunchRequest.idea_version == idea.version))
    sku = None
    if request and request.sku_id:
        query = rows(SKU, tenant).where(SKU.id == request.sku_id)
        sku = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    plan = launch.plan_for_idea(db, tenant, idea.id, idea.version, lock=lock) if idea.committee_managed else None
    decision = research.row(db, CommitteeDecision, tenant, plan.decision_id) if plan else None
    return Source(offer, header, brief, candidate, idea, plan, sku, decision,
                  terms_schema.QuoteTerms.model_validate(offer.terms),
                  terms_schema.SupplierQuoteTarget.model_validate(header.target),
                  terms_schema.FinanceInputs.model_validate(offer.finance) if offer.finance else None)


def current_rows(db, data):
    return list(db.scalars(rows(SupplierSelectionDecision, data.tenant).where(
        SupplierSelectionDecision.scope_id == data.scope_id, SupplierSelectionDecision.is_current.is_(True))))


def public_selection(db, row):
    supplier = research.row(db, Supplier, row.tenant_id, row.supplier_id)
    sample = research.row(db, SupplierSample, row.tenant_id, row.sample_id) if row.sample_id else None
    return s.SelectionSummary(id=row.id, name=supplier.name, assignment=row.assignment, idea_id=row.idea_id, idea_rfq_id=row.basis['rfq_id'], supplier_id=row.supplier_id,
        candidate_id=row.candidate_id, offer_id=row.offer_id, sample_id=row.sample_id,
        sample_status=sample.status if sample else None, sku_id=row.sku_id, binding_id=row.binding_id, version=row.version)


def sample_rows(db, data):
    return db.execute(rows(SupplierSample, data.tenant).add_columns(SupplierSampleSourcing).join(
        SupplierSampleSourcing, and_(SupplierSampleSourcing.sample_id == SupplierSample.id,
                                    SupplierSampleSourcing.tenant_id == data.tenant)).where(
        SupplierSampleSourcing.offer_id == data.offer.id, SupplierSampleSourcing.plan_id == (
            data.plan.id if data.plan else None)).order_by(SupplierSample.created_at.desc(), SupplierSample.id)).all()


def sample_basis(db, data, sample_id=None):
    items = sample_rows(db, data)
    if sample_id:
        if not (item := next((item for item in items if item[0].id == sample_id), None)):
            research.row(db, SupplierSample, data.tenant, sample_id)
            raise HTTPException(422, 'Образец относится к другому КП или плану запуска')
        return item
    return next((item for item in items if item[0].status == 'accepted'), items[0] if items else (None, None))


def source_issues(db, data):
    issues = []
    if data.offer.status != 'confirmed' or data.rfq.status == 'cancelled':
        issues.append('Нужно действующее КП, подтверждённое закупщиком')
    if data.candidate.status in BLOCKED:
        issues.append('Кандидат отклонён или заблокирован')
    if data.candidate.supplier_id:
        supplier = research.row(db, Supplier, data.tenant, data.candidate.supplier_id)
        if supplier.status in BLOCKED:
            issues.append('Поставщик заблокирован или отклонён')
    if data.idea.committee_managed:
        case = db.scalar(rows(CommitteeCase, data.tenant).where(CommitteeCase.idea_id == data.idea.id))
        if not data.decision or not case or case.state != 'approved' or data.decision.outcome != 'introduce':
            issues.append('Нужно решение комитета «Вводим» по текущей версии идеи')
        else:
            snapshot = research.row(db, CommitteeSnapshot, data.tenant, data.decision.snapshot_id)
            if data.brief.idea_version not in (snapshot.idea_version, data.idea.version):
                issues.append('ТЗ относится к другой версии идеи')
    elif data.brief.idea_version != data.idea.version:
        issues.append('ТЗ относится к другой версии идеи')
    return issues


def committee_rules(db, data, supplier, sample, economics, *, at_order=False, trial=False, sales=False):
    if not data.decision:
        return [], []
    conditions = list(db.scalars(rows(CommitteeCondition, data.tenant).where(
        CommitteeCondition.decision_id == data.decision.id).order_by(CommitteeCondition.id)))
    day = launch.local_today(db, data.tenant).isoformat()
    violations = []
    for condition in conditions:
        requirement = condition.requirement
        if (at_order and requirement['stage'] == 'before_sales') or (sales and requirement['stage'] != 'before_sales'):
            continue
        rule = requirement.get('supplier_rule')
        valid_until = (condition.evidence or {}).get('valid_until')
        verified = condition.status == 'verified' and (not valid_until or valid_until >= day)
        if rule:
            kind = rule['kind']
            if kind == 'sample_accepted' and trial:
                continue  # the trial can provide the evidence for this condition
            okay = {
                'sample_accepted': sample is not None and sample.status == 'accepted',
                'fixed_supplier': supplier is not None and supplier.id == rule.get('supplier_id'),
                'max_unit_tco': economics is not None and economics.tco_unit is not None
                    and economics.tco_unit <= Decimal(rule.get('max_unit_tco') or 0),
                'valid_document': verified and bool(valid_until),
            }[kind]
        else:
            okay = (not at_order or requirement['stage'] == 'before_sales') or verified
        if not okay:
            violations.append(requirement['description'])
    return violations, [(c.id, c.version) for c in conditions]


def candidate_card(db, data, card):
    evidence = {row.field: row.value for row in db.scalars(rows(SupplierCandidateEvidence, data.tenant).where(
        SupplierCandidateEvidence.candidate_id == data.candidate.id, SupplierCandidateEvidence.status == 'verified'))}
    country, legal_id = evidence.get('country'), evidence.get('legal_id')
    inferred = s.SupplierCardInput(name=data.candidate.name, country=country, legal_id=legal_id or '') if (
        isinstance(country, str) and 2 <= len(country.strip()) <= 100 and len(data.candidate.name.strip()) >= 3
        and (legal_id is None or isinstance(legal_id, str) and len(legal_id.strip()) <= 80)) else None
    return card or inferred, inferred


def domain(value):
    try:
        return (urlsplit(value or '').hostname or '').removeprefix('www.').casefold()
    except ValueError:
        return ''


def directory_matches(db, data, card):
    legal = discovery.manufacturer_legal_key(card.country, card.legal_id) if card else None
    source_domain = domain(data.candidate.source_url)
    query = rows(Supplier, data.tenant).add_columns(ManufacturerProfile).outerjoin(
        ManufacturerProfile, and_(ManufacturerProfile.supplier_id == Supplier.id,
                                  ManufacturerProfile.tenant_id == data.tenant)).order_by(Supplier.name, Supplier.id)
    result = []
    for supplier, profile in db.execute(query):
        reason = None
        if legal and profile and profile.legal_key == legal:
            reason = 'registration'
        elif compare.normalize_label(supplier.name) == compare.normalize_label(card.name if card else data.candidate.name):
            reason = 'name'
        elif source_domain and profile and source_domain == domain(profile.details.get('website')):
            reason = 'domain'
        if reason:
            result.append(s.DirectoryMatch(id=supplier.id, name=supplier.name, country=supplier.country,
                reason=reason, blocked=supplier.status in BLOCKED))
    return sorted(result, key=lambda match: match.reason != 'registration')


def economics_for(data, target):
    return compare.normalize(target, data.terms, data.finance, today=offers.today())


def composition_changed(db, data):
    if not data.sku or not data.rfq.linked_rfq_id:
        return False
    header = research.row(db, RFQRequest, data.tenant, data.rfq.linked_rfq_id)
    before = header.source_snapshot.get('food') or {}
    current = db.execute(select(FoodSpecification.ingredients, FoodSpecification.allergens, FoodSpecification.net_weight_g)
        .where(FoodSpecification.tenant_id == data.tenant, FoodSpecification.sku_id == data.sku.id)).first()
    ingredients, allergens, weight = current if current else (None, None, None)
    expected = (compare.normalize_label(before.get('ingredients') or ''), sorted(before.get('allergens') or []),
                Decimal(before['net_weight_g']) if before.get('net_weight_g') is not None else None)
    return expected != (compare.normalize_label(ingredients or ''), sorted(allergens or []), weight)


def order_budget(db, data, quantity, unit_cost):
    if not data.plan or not data.plan.confirmed_by or data.plan.launched_on:
        return []
    lines, _, _, _ = launch.budget(db, data.plan, batch_probe=quantity * unit_cost)
    part = next(line for line in lines if line['article'] == 'batch')
    if part['limit'] is None:
        return ['В смете нет лимита статьи «Партия»']
    return ['Стоимость партии выше лимита сметы запуска'] if part['excess'] is not None else []


def condition_row(db, tenant, sku, supplier):
    return db.scalar(rows(SupplierSKUCondition, tenant).where(
        SupplierSKUCondition.sku_id == sku.id, SupplierSKUCondition.supplier_id == supplier.id)) if sku and supplier else None


def preview(db, user, body, *, lock=False):
    data = source(db, user, body.offer_id, lock=lock)
    research.row(db, Idea, data.tenant, body.idea_id)
    if data.idea.id != body.idea_id:
        raise HTTPException(422, 'КП относится к другой идее')
    if data.idea.version != body.expected_version:
        raise HTTPException(409, 'Версия идеи изменилась')
    current = current_rows(db, data)
    prior = next((row for row in current if row.assignment == body.assignment), None)
    selected_id = body.supplier_id or data.candidate.supplier_id
    supplier = research.row(db, Supplier, data.tenant, selected_id) if selected_id else None
    if supplier and lock:
        db.refresh(supplier, with_for_update=True)
    sample, _ = sample_basis(db, data, body.sample_id or (
        prior.sample_id if prior and prior.offer_id == data.offer.id else None))
    card, suggested = candidate_card(db, data, body.card)
    matches = directory_matches(db, data, card)
    verified_registration = discovery.manufacturer_legal_key(suggested.country, suggested.legal_id) if suggested else None
    mismatching_registration = bool(body.card and verified_registration and
        discovery.manufacturer_legal_key(card.country, card.legal_id) != verified_registration)
    target = body.target if body.action == 'order' and body.target else data.target
    economics = economics_for(data, target)
    missing = source_issues(db, data) + list(economics.reasons)
    changes = []
    if mismatching_registration:
        missing.append('Указанный регистрационный номер и страна расходятся с проверенными данными кандидата')
    if not supplier and not card:
        missing.append('Для новой карточки укажите название и страну поставщика')
    if not supplier and matches and not body.card:
        missing.append('Сравните карточки справочника и подтвердите способ переноса')
    if not supplier and any(match.reason == 'registration' for match in matches):
        missing.append('Поставщик с таким регистрационным номером уже есть. Свяжите его карточку')
    if supplier and supplier.status in BLOCKED:
        missing.append('Поставщик заблокирован или отклонён')
    if supplier and any(match.reason == 'registration' and match.id != supplier.id for match in matches):
        missing.append('Выбранная карточка не совпадает с регистрационным номером')
    if data.candidate.supplier_id and (data.candidate.supplier_id != selected_id or body.card):
        missing.append('Кандидат уже связан с карточкой поставщика. Используйте эту карточку')
    if supplier and any(row.supplier_id == supplier.id and row.assignment != body.assignment for row in current):
        missing.append('Этот поставщик уже выбран для другого назначения')
    if economics.tco_batch is not None and economics.tco_batch >= Decimal('10000000000000000'):
        missing.append('Полная стоимость превышает диапазон штатного КП')
    if economics.order_units is not None and not economics.reasons:
        factor = compare.quantity_factor(data.terms)
        tier = next(tier for tier in data.terms.tiers if compare.validate_tier(tier, economics.order_units) is None)
        if max(tier.moq * factor, tier.multiple * factor, target.units) > 10_000_000:
            missing.append('МОК, кратность или объём превышают диапазон закупок')
    if data.terms.lead_days is None or data.terms.lead_days > 365:
        missing.append('Укажите в КП срок поставки до 365 дней')
    if data.sku and data.sku.status == 'archived':
        missing.append('SKU архивирован')
    if prior:
        if body.action == 'select' and prior.offer_id == data.offer.id:
            missing.append('Это КП уже выбрано. Для переноса воспользуйтесь действием по текущему выбору')
        if body.action == 'select' and not body.reason.strip():
            missing.append('Укажите причину смены поставщика или основания')
        changes.append('Текущий выбор сохраняется в истории')
    if body.action in ('transfer', 'order'):
        if not prior or prior.offer_id != data.offer.id or prior.supplier_id != selected_id:
            missing.append('Сначала выберите поставщика и текущее КП')
        if not data.sku:
            missing.append('Для переноса условий нужен черновик SKU')
        if body.action == 'order' and prior and not prior.binding_id:
            missing.append('Сначала перенесите условия SKU')
    if body.action != 'order' and (body.target is not None or body.unit_cost is not None):
        missing.append('Изменённый заказ проверяется отдельным предпросмотром закупки')
    if not data.sku and body.action == 'select':
        changes.append('Выбор сохранится и будет ждать переноса условий после появления SKU')
    elif data.sku and body.action != 'order':
        changes.append('КП и RFQ будут связаны с SKU, условия получат новую версию')
    if target.units != data.target.units:
        changes.append('Объём отличается от запроса КП')
    if target.packing != data.target.packing or target.delivery_point != data.target.delivery_point:
        changes.append('Фасовка или точка поставки отличаются от запроса КП')
    binding = condition_row(db, data.tenant, data.sku, supplier)
    contract = None
    if binding and binding.reference_kind == 'contract':
        try:
            contract = bindings.reference(db, user, 'contract', binding.reference_id, supplier.id, data.sku.id)
        except HTTPException as error:
            if error.status_code not in (404, 422):
                raise
            changes.append('Основание действующих условий из договора недоступно')
        if contract and body.action != 'order':
            changes.append('Новая версия условий получит подтверждённое КП в качестве основания')
    primary = db.scalar(rows(SupplierSKUCondition, data.tenant).where(
        SupplierSKUCondition.sku_id == data.sku.id, SupplierSKUCondition.assignment == 'primary',
        SupplierSKUCondition.state == 'active')) if data.sku else None
    if body.action == 'transfer' and prior and binding and prior.binding_id == binding.id and bindings.current(db, user, binding):
        missing.append('Условия этого выбора уже перенесены')
    if body.action == 'order' and prior and (
        not binding or binding.id != prior.binding_id or binding.state != 'active'
        or not bindings.current(db, user, binding)
        or binding.reference_id != data.offer.linked_supplier_quote_id
    ):
        missing.append('Действующие условия SKU изменились. Нужна повторная сверка')
    if data.plan and not data.plan.confirmed_by and body.action == 'order':
        missing.append('Смету запуска должен подтвердить финансист')
    violations, criteria_versions = committee_rules(db, data, supplier, sample, economics, at_order=body.action == 'order')
    unit_cost = body.unit_cost if body.unit_cost is not None else economics.tco_unit
    if unit_cost is not None:
        violations.extend(order_budget(db, data, target.units, unit_cost))
    if body.action == 'order' and body.unit_cost is not None and economics.tco_unit is not None and body.unit_cost > economics.tco_unit:
        violations.append('Цена заказа выше подтверждённого расчёта КП')
    if body.action == 'order' and target.units != data.target.units:
        missing.append('Подтвердите КП на новый объём и обновите выбор')
    if body.action == 'order' and composition_changed(db, data):
        changes.append('В спецификации SKU изменились состав, аллергены или масса нетто')
        missing.append('Подтвердите КП по изменённой спецификации и обновите выбор')
    if body.action == 'order' and (not unit_cost or unit_cost <= 0):
        missing.append('Нет положительной расчётной стоимости заказа')
    if body.action == 'order' and body.assignment != 'primary':
        missing.append('Для первой серийной закупки требуется основной поставщик')
    if data.rfq.linked_rfq_id or data.offer.linked_supplier_quote_id:
        if data.sku and supplier:
            for model, identity in ((RFQRequest, data.rfq.linked_rfq_id), (Quote, data.offer.linked_supplier_quote_id)):
                if identity:
                    linked = research.row(db, model, data.tenant, identity)
                    if (linked.sku_id, linked.supplier_id) != (data.sku.id, supplier.id):
                        missing.append('Основание уже перенесено к другой паре поставщик и SKU')
    fingerprint = digest({
        'input': body.model_dump(mode='json', include=set(s.SelectionInput.model_fields)),
        'versions': [data.idea.version, data.brief.revision, data.candidate.version, data.offer.version, data.rfq.version,
                     data.sku.version if data.sku else None, supplier.version if supplier else None,
                     data.plan.version if data.plan else None, sample.version if sample else None],
        'sample_id': sample.id if sample else None,
        'current': [(row.id, row.version) for row in sorted(current, key=lambda row: row.assignment)],
        'binding': [binding.id, binding.version] if binding else None, 'contract': contract,
        'primary': [primary.id, primary.version] if primary else None,
        'conditions': criteria_versions, 'missing': missing, 'violations': violations,
        'matches': [match.model_dump() for match in matches], 'card': card.model_dump() if card else None,
        'links': [data.offer.linked_supplier_quote_id, data.rfq.linked_rfq_id],
    })
    order = None
    if data.sku and supplier and unit_cost and body.action == 'order' and not (violations or missing):
        order = s.SelectionOrder(sku_id=data.sku.id, supplier_id=supplier.id, quantity=target.units,
            unit_cost=str(unit_cost), expected_on=offers.today() + timedelta(days=data.terms.lead_days))
    result = s.SelectionPreview(fingerprint=fingerprint, idea_version=data.idea.version, offer_version=data.offer.version,
        candidate_version=data.candidate.version, rfq_version=data.rfq.version,
        sku_version=data.sku.version if data.sku else None, supplier_version=supplier.version if supplier else None,
        binding_version=binding.version if binding else None, contract_version=contract['version'] if contract else None,
        selection_version=prior.version if prior else None,
        estimate_version=data.plan.estimate_version if data.plan else None,
        estimate_confirmed=bool(data.plan.confirmed_by) if data.plan else None,
        missing=list(dict.fromkeys(missing)), violations=violations, changes=changes, matches=matches, card=suggested,
        current=public_selection(db, prior) if prior else None, order=order, can_apply=not (missing or violations))
    return result, data, (supplier, sample, card, prior, binding, primary, economics)


def receipt(db, user, key, payload):
    fingerprint = digest({'actor': user['id'], **payload})
    previous = db.scalar(rows(SupplierSelectionCommand, user['tenant_id']).where(SupplierSelectionCommand.request_key == key))
    if previous and previous.request_hash != fingerprint:
        raise HTTPException(409, 'Ключ уже использован для другой команды')
    return previous, fingerprint


def save_receipt(db, user, key, fingerprint, result):
    db.add(SupplierSelectionCommand(tenant_id=user['tenant_id'], request_key=key,
        request_hash=fingerprint, result=result.model_dump(mode='json')))


def committee_task(db, user, data):
    if not data.decision:
        return
    item = research.row(db, CommitteeItem, data.tenant, data.decision.item_id)
    meeting = research.row(db, CommitteeMeeting, data.tenant, item.meeting_id)
    person = next((p for p in staff(db, data.tenant).values() if p.subject == meeting.secretary_subject), None)
    from .role_policies import bases_for_codes
    roles = bases_for_codes(db, data.tenant, person.roles) if person else set()
    role = next((r for r in ('product_manager', 'head', 'admin', 'buyer', 'finance', 'analyst',
        'marketplace_manager', 'designer', 'logistician') if r in roles), 'head')
    if db.scalar(rows(Task, data.tenant).where(
            Task.source == COMMITTEE_LAUNCH_SOURCE_PREFIX + REVIEW_KIND, Task.object_ref == data.plan.id,
            Task.status.not_in(('done', 'cancelled')))):
        return
    platform_tasks.assortment_milestone(db, user, data.plan.id, REVIEW_KIND,
        'Нужно новое решение комитета', role, person.id if person else None, None, launch.href(data.plan.id, 'sample'))
    log(db, user, 'supplier_selection.committee_review_required', {'plan_id': data.plan.id, 'offer_id': data.offer.id})


def transfer(db, user, data, body, supplier, binding, primary, economics):
    units = data.target.units
    terms = data.terms
    finance = data.finance
    tier = next(tier for tier in terms.tiers if compare.validate_tier(tier, economics.order_units) is None)
    factor = compare.quantity_factor(terms)
    source_ref = f'КП по идее, редакция {data.offer.revision} · {data.offer.id}'
    quote_id = data.offer.linked_supplier_quote_id
    if not quote_id:
        # The old quote stores per-item price at cent precision. Allocate the
        # rounding remainder and the one-off cost to the existing extra-cost field.
        costs = {key: cost.amount_rub if cost.treatment == 'add' else Decimal(0) for key in
                 terms_schema.SupplierQuoteCosts.model_fields if (cost := getattr(finance.costs, key))}
        base = max(Decimal(0), economics.tco_batch - sum(costs.values()))
        unit_price = (base / units).quantize(Decimal('.01'), rounding=ROUND_DOWN)
        other = {key: costs[key].quantize(Decimal('.01'), rounding=ROUND_DOWN)
                 for key in ('duties', 'taxes', 'certification')}
        delivery = economics.tco_batch - unit_price * units - sum(other.values())
        quote = Quote(tenant_id=data.tenant, supplier_id=supplier.id, sku_id=data.sku.id, quantity=units,
                      unit_price=unit_price, currency='RUB', exchange_rate=Decimal(1), rate_date=finance.rate_on,
                      shipping=delivery, duties=other['duties'], tax=other['taxes'],
                      certification=other['certification'], source=source_ref)
        db.add(quote)
        db.flush()
        quote_id = quote.id
        data.offer.linked_supplier_quote_id = quote_id
        data.offer.version += 1
        log(db, user, 'supplier.quote_created', {'id': quote_id, 'supplier_id': supplier.id, 'sku_id': data.sku.id,
            'offer_id': data.offer.id, 'tco_rub': str(quote_totals(quote)[0])})
    if not data.rfq.linked_rfq_id:
        snapshot = rfq.source_snapshot(db, data.tenant, supplier.id, data.sku.id)
        snapshot['idea_rfq_id'] = data.rfq.id
        header = RFQRequest(tenant_id=data.tenant, supplier_id=supplier.id, sku_id=data.sku.id, quantity=units,
            deadline_at=datetime.combine(data.rfq.deadline, time(18), timezone.utc),
            conditions=data.target.packing, conditions_source=source_ref, source_snapshot=snapshot,
            text=data.rfq.letter, status='closed', creator=user['id'], idempotency_key='pp3:' + data.rfq.id,
            fingerprint=rfq.fingerprint(snapshot))
        db.add(header)
        db.flush()
        data.rfq.linked_rfq_id = header.id
        data.rfq.version += 1
        log(db, user, 'supplier_selection.rfq_linked', {'id': header.id, 'idea_rfq_id': data.rfq.id})
    reference = bindings.reference(db, user, 'quote', quote_id, supplier.id, data.sku.id)
    replacement = bindings.Replacement(binding_id=primary.id, version=primary.version) if (
        primary and primary.supplier_id != supplier.id and body.assignment == 'primary') else None
    result = bindings.save(db, user, data.sku.id, supplier.id, bindings.Input(
        version=binding.version if binding else 0, supplier_version=supplier.version, sku_version=data.sku.version,
        assignment=body.assignment, state='active', lead_days=terms.lead_days, moq=tier.moq * factor,
        pack_units=tier.multiple * factor,
        conditions=' · '.join(filter(None, (terms.packing, terms.delivery_point, terms.delivery_terms, terms.payment_terms)))[:2000].strip(),
        source_ref=source_ref, effective_on=offers.today(), reference_kind='quote', reference_id=quote_id,
        reference_hash=bindings.digest(reference), replace_primary=replacement,
        idempotency_key=uuid5(NAMESPACE_URL, f'pp3:{data.tenant}:{body.request_key}')))
    log(db, user, 'supplier_sku_conditions.saved', {'id': result['binding_id'], 'version': result['version'],
        'sku_id': data.sku.id, 'supplier_id': supplier.id, 'offer_id': data.offer.id})
    return result['binding_id']


def attach_candidate(db, user, data, supplier):
    if data.candidate.supplier_id == supplier.id:
        return
    claim(db, data.candidate, data.candidate.version)
    data.candidate.supplier_id = supplier.id
    log(db, user, 'discovery.promoted', {'id': data.candidate.id, 'supplier_id': supplier.id})


def apply(db, user, body):
    tenant = user['tenant_id']
    research.lock_tenant(db, tenant)
    previous, fingerprint = receipt(db, user, body.request_key, {'selection': body.model_dump(mode='json')})
    if previous:
        if reasons := previous.result.get('rejected'):
            raise CommitteeSelectionRejected(reasons)
        return s.SelectionSummary.model_validate(previous.result)
    result, data, (supplier, sample, card, prior, binding, primary, economics) = preview(db, user, body, lock=True)
    if result.fingerprint != body.fingerprint:
        raise HTTPException(409, 'Источники или текущий выбор изменились. Откройте предпросмотр снова')
    if result.violations and data.plan:
        reasons = result.violations + result.missing
        committee_task(db, user, data)
        db.add(SupplierSelectionCommand(tenant_id=tenant, request_key=body.request_key,
            request_hash=fingerprint, result={'rejected': reasons}))
        raise CommitteeSelectionRejected(reasons)
    if not result.can_apply:
        raise HTTPException(422, {'message': 'Выбор или перенос невозможен', 'reasons': result.violations + result.missing})
    if body.action == 'order':
        raise HTTPException(422, 'Условия проверены. Создайте черновик в разделе «Закупки»')
    if not supplier:
        tier = next(tier for tier in data.terms.tiers if compare.validate_tier(tier, economics.order_units) is None)
        factor = compare.quantity_factor(data.terms)
        supplier = discovery.create_manufacturer(db, user, data.candidate, name=card.name, country=card.country,
            legal_id=card.legal_id, lead_days=data.terms.lead_days, moq=tier.moq * factor, pack_size=tier.multiple * factor,
            conditions_source=f'Подтверждённое КП {data.offer.id}', confirmed=True)
    attach_candidate(db, user, data, supplier)
    if sample and (sample.supplier_id != supplier.id or (data.sku and sample.sku_id != data.sku.id)):
        from ..domains.samples import record
        claim(db, sample, sample.version)
        sample.supplier_id = supplier.id
        sample.sku_id = data.sku.id if data.sku else sample.sku_id
        record(db, sample, user, 'sourced')
    binding_id = transfer(db, user, data, body, supplier, binding, primary, economics) if data.sku else None
    if prior:
        prior.is_current = False
        db.flush()
    selection = SupplierSelectionDecision(tenant_id=tenant, scope_id=data.scope_id,
        plan_id=data.plan.id if data.plan else None, idea_id=data.idea.id, idea_version=data.idea.version,
        candidate_id=data.candidate.id, candidate_version=data.candidate.version, offer_id=data.offer.id,
        offer_version=data.offer.version, sample_id=sample.id if sample else None,
        committee_decision_id=data.decision.id if data.decision else None, supplier_id=supplier.id,
        sku_id=data.sku.id if data.sku else None, binding_id=binding_id, previous_id=prior.id if prior else None,
        assignment=body.assignment, actor=user['id'], reason=body.reason.strip() or (
            'Перенос условий SKU' if body.action == 'transfer' else 'Подтверждённое КП'), version=prior.version + 1 if prior else 1,
        basis={'confirmed_offer_version': result.offer_version, 'rfq_id': data.rfq.id,
               'target': data.target.model_dump(mode='json'), 'fingerprint': result.fingerprint,
               'tco_unit': str(economics.tco_unit), 'tco_batch': str(economics.tco_batch)})
    db.add(selection)
    db.flush()
    if data.plan:
        data.plan.version += 1
        if body.assignment == 'primary':
            status = 'done' if sample and sample.status == 'accepted' else 'in_progress'
            launch.set_milestone(db, user, data.plan, 'sample', status=status, reopen=True)
        platform_tasks.finish_assortment_task(db, user, data.plan.id, REVIEW_KIND)
    log(db, user, 'supplier_selection.' + body.action, {'id': selection.id, 'previous_id': selection.previous_id,
         'plan_id': selection.plan_id, 'supplier_id': supplier.id, 'offer_id': data.offer.id, 'sku_id': selection.sku_id,
         'binding_id': binding_id, 'sample_id': selection.sample_id, 'version': selection.version})
    result = public_selection(db, selection)
    save_receipt(db, user, body.request_key, fingerprint, result)
    return result


def check_purchase(db, user, plan, stage, order=None, trial=None):
    conditions = list(db.scalars(rows(CommitteeCondition, plan.tenant_id).where(
        CommitteeCondition.decision_id == plan.decision_id)))
    current = db.scalar(rows(SupplierSelectionDecision, plan.tenant_id).where(
        SupplierSelectionDecision.plan_id == plan.id, SupplierSelectionDecision.is_current.is_(True),
        SupplierSelectionDecision.assignment == 'primary'))
    if trial:
        data = source(db, user, trial.offer_id)
        problems = source_issues(db, data)
        if trial.plan_id != plan.id or not data.terms.valid_until or data.terms.valid_until < offers.today():
            problems.append('Основание пробной партии просрочено или относится к другому запуску')
        supplier = research.row(db, Supplier, plan.tenant_id, order.supplier_id)
        problems.extend(committee_rules(db, data, supplier, None, economics_for(data, data.target), at_order=True, trial=True)[0])
    elif current and stage == 'before_sales':
        data = source(db, user, current.offer_id)
        supplier = research.row(db, Supplier, data.tenant, current.supplier_id)
        sample, _ = sample_basis(db, data, current.sample_id)
        economics = terms_schema.SupplierQuoteEconomics(tco_unit=Decimal(current.basis['tco_unit']))
        problems = committee_rules(db, data, supplier, sample, economics, sales=True)[0]
    elif current:
        problems = check_order_basis(db, user, current, order)
    elif any(c.requirement.get('supplier_rule') and (
            c.requirement['stage'] == stage) for c in conditions):
        problems = ['Выберите основного поставщика по подтверждённому КП']
    else:
        return
    if not trial and current and order and stage == 'before_purchase':
        data = source(db, user, current.offer_id)
        problems.extend(order_budget(db, data, order.quantity, order.unit_cost))
    if problems:
        raise HTTPException(422, {'message': 'Условия закупки требуют повторной сверки', 'reasons': problems})


def check_order_basis(db, user, selection, order):
    data = source(db, user, selection.offer_id)
    supplier = research.row(db, Supplier, data.tenant, selection.supplier_id)
    sample, _ = sample_basis(db, data, selection.sample_id)
    economics = economics_for(data, data.target)
    problems = source_issues(db, data) + economics.reasons
    if composition_changed(db, data):
        problems.append('Спецификация SKU изменилась. Подтвердите КП на новый состав')
    problems.extend(committee_rules(db, data, supplier, sample, economics, at_order=True)[0])
    binding = condition_row(db, data.tenant, data.sku, supplier)
    if not binding or binding.id != selection.binding_id or binding.state != 'active' or binding.assignment != 'primary' or (
            binding.reference_id != data.offer.linked_supplier_quote_id or not bindings.current(db, user, binding)):
        problems.append('Перенесите действующие условия основного поставщика в SKU')
    if order:
        if (order.supplier_id, order.sku_id) != (selection.supplier_id, selection.sku_id):
            problems.append('Заказ относится к другому поставщику или SKU')
        if order.quantity != data.target.units:
            problems.append('Объём заказа изменился. Подтвердите КП на новый объём')
        if economics.tco_unit is not None and order.unit_cost > economics.tco_unit:
            problems.append('Цена заказа выше подтверждённого расчёта КП')
    return problems


def comparison_basis(db, user, idea, offer):
    data = source(db, user, offer.id)
    sample, _ = sample_basis(db, data)
    supplier = research.row(db, Supplier, data.tenant, data.candidate.supplier_id) if data.candidate.supplier_id else None
    economics = economics_for(data, data.target)
    issues = source_issues(db, data)
    issues.extend(committee_rules(db, data, supplier, sample, economics)[0])
    if economics.tco_unit is not None:
        issues.extend(order_budget(db, data, data.target.units, economics.tco_unit))
    scores = (sample.evaluation or {}).get('scores', []) if sample else []
    from .supplier_research_samples import is_manager
    manage = is_manager(user)
    return s.SelectionComparison(offer_id=offer.id, offer_version=offer.version, idea_id=idea.id, idea_version=idea.version,
        draft_sku_id=data.sku.id if data.sku else None,
        sample_id=sample.id if sample else None, sample_status=sample.status if sample else None,
        average=round(sum(score['score'] for score in scores) / len(scores), 1) if scores else None,
        conditions=issues, current=[public_selection(db, row) for row in current_rows(db, data)
                                    if row.candidate_id == data.candidate.id],
        can_select=manage, can_sample=manage)


def validate_order_selection(db, user, identity, order):
    row = research.row(db, SupplierSelectionDecision, user['tenant_id'], identity)
    if not row.is_current or row.assignment != 'primary':
        raise HTTPException(409, 'Выбор основного поставщика изменился')
    if problems := check_order_basis(db, user, row, order):
        raise HTTPException(422, {'message': 'Условия закупки требуют повторной сверки', 'reasons': problems})
