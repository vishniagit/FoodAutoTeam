"""Idea references, funding and assigned evaluations for supplier samples."""
from decimal import Decimal

from fastapi import HTTPException
from ..models import now
from ..sample_models import SupplierSample
from ..security import effective_roles, permissions
from ..supplier_selection_models import SupplierSampleSourcing, SupplierSelectionDecision
from ..workspace_models import Employee, Supplier
from . import committee_launch as launch, platform_tasks, supplier_idea_offers as offers
from . import supplier_research as research, supplier_selection as selection, supplier_selection_contracts as s
from .audit import log
from .committee_common import rows, staff
from .operations import claim, money
from .role_policies import bases_for_codes

CHECKLIST = {'characteristics': 'Характеристики', 'labeling': 'Маркировка', 'documents': 'Документы', 'tasting': 'Дегустация'}
SAMPLE_PREFIX = 'pp3:'
REVIEW_ROLES = ('logistician', 'product_manager', 'buyer', 'head', 'analyst', 'finance', 'marketplace_manager', 'designer', 'admin')


def research_sample(db, sample):
    return link_for(db, sample.tenant_id, sample.id) if sample.request_key.startswith(SAMPLE_PREFIX) else None


def link_for(db, tenant, identity):
    return db.scalar(rows(SupplierSampleSourcing, tenant).where(SupplierSampleSourcing.sample_id == identity))


def verified_reviewer(db, tenant, identity):
    person = research.row(db, Employee, tenant, identity)
    if not person.active or not person.subject:
        raise HTTPException(422, 'Назначьте действующего сотрудника с личным входом')
    return person


def is_manager(user):
    return offers.MANAGE in permissions(user) and bool(effective_roles(user) & {'buyer', 'head', 'admin'})


def role_for(db, person):
    roles = bases_for_codes(db, person.tenant_id, person.roles)
    return next((role for role in REVIEW_ROLES if role in roles), 'viewer')


def own_reviews(db, user, link):
    return [p.id for p in staff(db, link.tenant_id).values() if p.subject == user['id']
            and p.id in ({link.quality_id} | set(link.tasters))]


def access(db, user, link):
    allowed = permissions(user)
    if is_manager(user) or offers.finance_visible(user) or own_reviews(db, user, link):
        return
    selected = db.scalar(rows(SupplierSelectionDecision, link.tenant_id).where(
        SupplierSelectionDecision.sample_id == link.sample_id, SupplierSelectionDecision.is_current.is_(True)))
    if selected and selected.plan_id and 'committee.read' in allowed:
        launch.accessible(db, user, selected.plan_id)
        return
    if selected and 'ideas.read' in allowed:
        return
    raise HTTPException(403, 'Образец доступен закупщику, финансисту и назначенным проверяющим')


def sample_href(identity):
    return f'/new-products?tab=samples&researchSample={identity}'


def status_actions(db, user, sample, link, data):
    if not is_manager(user):
        return ['evaluate'] if sample.status == 'received' and any(
            identity not in link.reviews for identity in own_reviews(db, user, link)) else []
    if not link.funded:
        if link.kind == 'sample':
            return ['fund']
        return ['prepare_trial'] if data.sku and not data.candidate.supplier_id and not link.order_id else []
    if sample.status == 'requested':
        return ['assign', 'shipped']
    if sample.status == 'shipped':
        return ['assign', 'received']
    if sample.status == 'received':
        actions = ['assign'] if not link.reviews else []
        if any(identity not in link.reviews for identity in own_reviews(db, user, link)):
            actions.append('evaluate')
        return actions
    if sample.status == 'evaluated':
        return ['accepted', 'rejected']
    return []


def view(db, user, sample, link, data=None):
    data = data or selection.source(db, user, link.offer_id)
    people = staff(db, link.tenant_id)
    reviewers = [s.SampleReviewer(id=p.id, name=p.name, quality='logistician' in bases_for_codes(db, link.tenant_id, p.roles))
                 for p in people.values() if p.subject and role_for(db, p) in REVIEW_ROLES] if is_manager(user) else []
    from ..domains.samples import serialize
    item = serialize(db, sample, user)
    scores = item['evaluation'].get('scores', [])
    score_rows = []
    if scores:
        score_rows = [s.SampleScore(criterion=key, score=score['score'], comment=score['comment'])
                      for key, score in zip(CHECKLIST, scores)]
    actions = status_actions(db, user, sample, link, data)
    pending_reviews = [identity for identity in own_reviews(db, user, link) if identity not in link.reviews]
    review_criteria = [key for key in CHECKLIST if (key == 'tasting' and any(p in link.tasters for p in pending_reviews))
                       or (key != 'tasting' and link.quality_id in pending_reviews)]
    trial_order = None
    if link.kind == 'trial' and not link.order_id and data.sku and data.candidate.supplier_id and is_manager(user) and (
            link.amount > 0 and money(link.amount / sample.quantity) * sample.quantity == link.amount):
        trial_order = s.SelectionOrder(sku_id=data.sku.id, supplier_id=data.candidate.supplier_id,
            quantity=sample.quantity, unit_cost=str(money(link.amount / sample.quantity)), expected_on=sample.due_on)
    card, matches = None, []
    if 'prepare_trial' in actions:
        card, _ = selection.candidate_card(db, data, None)
        matches = selection.directory_matches(db, data, card)
    return s.SampleView(id=sample.id, name=data.candidate.name, offer_id=data.offer.id, kind=link.kind, status=sample.status,
        amount=str(link.amount) if is_manager(user) or offers.finance_visible(user) else None, funded=link.funded,
        version=sample.version, quantity=sample.quantity, due_on=sample.due_on, order_id=link.order_id,
        lot=link.lot, quality_id=link.quality_id, tasters=link.tasters, scores=score_rows,
        quality_name=people[link.quality_id].name if link.quality_id in people else None,
        taster_names=[people[identity].name for identity in link.tasters if identity in people],
        suggested_card=card, matches=matches, tracking=item['tracking'],
        reason=sample.decision_reason or item['evaluation'].get('reason', ''), actions=actions, reviewers=reviewers,
        trial_order=trial_order, review_criteria=review_criteria)


def ensure_funding(db, user, data, link, *, request=False):
    if not data.plan:
        return True
    if not data.plan.confirmed_by:
        raise HTTPException(422, 'Смету запуска должен подтвердить финансист')
    if data.plan.launched_on:
        raise HTTPException(422, 'Запуск уже состоялся. Используйте обычный заказ образцов')
    if data.plan.estimate.get('limits', {}).get('samples') is None:
        raise HTTPException(422, 'В смете не задан лимит статьи «Образцы»')
    if request:
        lines, _, _, _ = launch.budget(db, data.plan, sample_candidate=link)
        if any(line['excess'] is not None for line in lines):
            launch.request_exposure(db, user, data.plan, sample=link, reason='Заказ образца по подтверждённому КП')
            return False
    else:
        launch.check_exposure(db, user, data.plan, 'sample.request', sample=link)
    return True


def create(db, user, body):
    if not is_manager(user):
        raise HTTPException(403, 'Образцы заказывает закупщик')
    tenant = user['tenant_id']
    research.lock_tenant(db, tenant)
    previous, fingerprint = selection.receipt(db, user, body.request_key, {'sample_request': body.model_dump(mode='json')})
    if previous:
        return s.SampleView.model_validate(previous.result)
    data = selection.source(db, user, body.offer_id, lock=True)
    if body.expected_version != data.offer.version:
        raise HTTPException(409, 'Версия КП изменилась')
    reasons = selection.source_issues(db, data)
    today = offers.today()
    if reasons or not data.terms.valid_until or data.terms.valid_until < today:
        raise HTTPException(422, reasons or ['Нужно КП с действующим сроком'])
    if body.due_on < today:
        raise HTTPException(422, 'Срок получения не может быть в прошлом')
    if data.plan and not data.plan.confirmed_by:
        raise HTTPException(422, 'Смету запуска должен подтвердить финансист')
    if data.plan and (data.plan.launched_on or data.plan.estimate.get('limits', {}).get('samples') is None):
        raise HTTPException(422, 'Для образца нужен текущий запуск с лимитом статьи «Образцы»')
    if body.kind == 'trial' and (body.amount <= 0 or money(body.amount / body.quantity) * body.quantity != body.amount):
        raise HTTPException(422, 'Сумма пробной партии должна делиться на количество с точностью до копейки')
    from ..domains.samples import record
    sample = SupplierSample(tenant_id=tenant, request_key=SAMPLE_PREFIX + body.request_key, request_hash=fingerprint,
        supplier_id=data.candidate.supplier_id, sku_id=data.sku.id if data.sku else None,
        quantity=body.quantity, due_on=body.due_on, criteria=list(CHECKLIST.values()), note=body.note)
    db.add(sample)
    db.flush()
    quality = launch.assigned_person(db, staff(db, tenant), tenant, 'logistician')
    if quality and not quality.subject:
        quality = None
    link = SupplierSampleSourcing(tenant_id=tenant, sample_id=sample.id, idea_id=data.idea.id,
        plan_id=data.plan.id if data.plan else None, candidate_id=data.candidate.id, offer_id=data.offer.id,
        offer_version=data.offer.version, kind=body.kind, amount=body.amount, quality_id=quality.id if quality else None)
    db.add(link)
    db.flush()
    link.funded = body.kind == 'sample' and ensure_funding(db, user, data, link, request=True)
    record(db, sample, user, 'requested')
    if link.funded:
        platform_tasks.assortment_milestone(db, user, sample.id, 'pp3_sample_request', 'Заказать и отследить образец',
                                           'buyer', None, None, sample_href(sample.id))
    result = view(db, user, sample, link, data)
    selection.save_receipt(db, user, body.request_key, fingerprint, result)
    return result


def reviewer_task(db, user, sample, person):
    platform_tasks.assortment_milestone(db, user, sample.id, 'pp3_sample_review_' + person.id,
        'Заполнить чек-лист образца', role_for(db, person), person.id, None, sample_href(sample.id))


def assign(db, user, sample, link, body):
    if not body.quality_id or not body.tasters or len(set(body.tasters)) != len(body.tasters):
        raise HTTPException(422, 'Назначьте проверяющего и участников дегустации без повторов')
    ids = {body.quality_id, *body.tasters}
    people = {identity: verified_reviewer(db, link.tenant_id, identity) for identity in ids}
    if any(role_for(db, person) == 'viewer' for person in people.values()):
        raise HTTPException(422, 'Назначьте сотрудника с рабочей ролью')
    previous = {link.quality_id, *link.tasters} - {None}
    link.quality_id, link.tasters = body.quality_id, body.tasters
    for identity in previous - ids:
        platform_tasks.finish_assortment_task(db, user, sample.id, 'pp3_sample_review_' + identity)
    if sample.status == 'received':
        for person in people.values():
            reviewer_task(db, user, sample, person)


def evaluate(db, user, sample, link, body):
    ids = own_reviews(db, user, link)
    outstanding = [identity for identity in ids if identity not in link.reviews]
    if not outstanding:
        raise HTTPException(422, 'Оценки этого проверяющего уже сохранены')
    person = outstanding[0]
    criteria = [key for key in CHECKLIST if (key == 'tasting' and person in link.tasters)
                or (key != 'tasting' and person == link.quality_id)]
    scores = {score.criterion: score for score in body.scores}
    if set(scores) != set(criteria) or len(scores) != len(body.scores):
        raise HTTPException(422, 'Заполните все назначенные пункты чек-листа')
    link.reviews = {**link.reviews, person: {'actor': user['id'], 'at': now().isoformat(),
        'scores': {key: score.model_dump(mode='json') for key, score in scores.items()}}}
    platform_tasks.finish_assortment_task(db, user, sample.id, 'pp3_sample_review_' + person)
    if {link.quality_id, *link.tasters} <= set(link.reviews):
        result = []
        for key, label in CHECKLIST.items():
            values = [review['scores'][key] for review in link.reviews.values() if key in review['scores']]
            number = sum(v['score'] for v in values)
            score = (2 * number + len(values)) // (2 * len(values))
            result.append({'criterion': label, 'score': score, 'comment': ' · '.join(v['comment'] for v in values)[:2000]})
        sample.evaluation = {'scores': result, 'reason': 'Назначенные сотрудники заполнили чек-лист',
                             'actor': user['id'], 'at': now().isoformat()}
        sample.status = 'evaluated'
        platform_tasks.assortment_milestone(db, user, sample.id, 'pp3_sample_decision', 'Принять решение по образцу',
                                           'buyer', None, None, sample_href(sample.id))


def command(db, user, identity, body):
    from ..domains.samples import record
    tenant = user['tenant_id']
    research.lock_tenant(db, tenant)
    sample = research.row(db, SupplierSample, tenant, identity)
    link = link_for(db, tenant, identity)
    if not link:
        raise HTTPException(404, 'Образец по идее не найден')
    access(db, user, link)
    old, fingerprint = selection.receipt(db, user, body.request_key,
        {'sample': identity, 'command': body.model_dump(mode='json')})
    if old:
        return s.SampleView.model_validate(old.result)
    if sample.version != body.expected_version:
        raise HTTPException(409, 'Версия образца изменилась')
    action = body.action
    if action == 'evaluate' and not own_reviews(db, user, link) or action != 'evaluate' and not is_manager(user):
        raise HTTPException(403, 'Действие доступно только ответственному сотруднику')
    data = selection.source(db, user, link.offer_id, lock=True)
    if action not in status_actions(db, user, sample, link, data):
        raise HTTPException(422, 'Недопустимый этап образца')
    claim(db, sample, body.expected_version)
    if action == 'prepare_trial':
        attach_trial_supplier(db, user, data, body)
        sample.supplier_id, sample.sku_id = data.candidate.supplier_id, data.sku.id
    elif action == 'fund':
        if not data.terms.valid_until or data.terms.valid_until < offers.today() or selection.source_issues(db, data):
            raise HTTPException(422, 'Основание заказа образца изменилось или просрочено')
        link.funded = ensure_funding(db, user, data, link)
        platform_tasks.assortment_milestone(db, user, sample.id, 'pp3_sample_request', 'Заказать и отследить образец',
                                           'buyer', None, None, sample_href(sample.id))
    elif action == 'assign':
        assign(db, user, sample, link, body)
    elif action == 'shipped':
        if len(body.tracking) < 3:
            raise HTTPException(422, 'Укажите трек или реквизиты ручного отслеживания')
        sample.tracking, sample.status = body.tracking, action
    elif action == 'received':
        if not link.quality_id or not link.tasters or len(body.lot) < 2:
            raise HTTPException(422, 'Укажите партию и назначьте всех проверяющих')
        link.lot, sample.status = body.lot, action
        platform_tasks.finish_assortment_task(db, user, sample.id, 'pp3_sample_request')
        for identity in {link.quality_id, *link.tasters}:
            reviewer_task(db, user, sample, verified_reviewer(db, tenant, identity))
    elif action == 'evaluate':
        evaluate(db, user, sample, link, body)
    else:
        if len(body.reason.strip()) < 3:
            raise HTTPException(422, 'Укажите замечания и основание решения')
        sample.status, sample.decision_reason, sample.decided_by = action, body.reason.strip(), user['id']
        platform_tasks.finish_assortment_task(db, user, sample.id, 'pp3_sample_decision')
        if action == 'accepted' and data.plan:
            sync_accepted_sample(db, user, data, sample)
    record(db, sample, user, {'assign': 'reassigned', 'evaluate': 'evaluated', 'fund': 'funded', 'prepare_trial': 'sourced'}.get(action, action))
    log(db, user, 'supplier_sample.' + action, {'id': sample.id, 'offer_id': data.offer.id, 'version': sample.version})
    result = view(db, user, sample, link, data)
    selection.save_receipt(db, user, body.request_key, fingerprint, result)
    return result


def sync_accepted_sample(db, user, data, sample):
    primary = next((row for row in selection.current_rows(db, data)
                    if row.assignment == 'primary' and row.offer_id == data.offer.id), None)
    if not primary:
        return
    supplier = research.row(db, Supplier, data.tenant, primary.supplier_id)
    economics = selection.economics_for(data, data.target)
    if selection.source_issues(db, data) or selection.committee_rules(db, data, supplier, sample, economics)[0]:
        return
    previous = research.row(db, SupplierSample, data.tenant, primary.sample_id) if primary.sample_id else None
    if not previous or previous.status != 'accepted':
        primary.sample_id = sample.id
        primary.version += 1
        data.plan.version += 1
        sample.supplier_id = supplier.id
        if data.sku:
            sample.sku_id = data.sku.id
        log(db, user, 'supplier_selection.sample_linked', {'id': primary.id, 'sample_id': sample.id, 'version': primary.version})
    launch.set_milestone(db, user, data.plan, 'sample', status='done')


def attach_trial_supplier(db, user, data, body):
    if selection.source_issues(db, data):
        raise HTTPException(422, 'Основание пробной партии изменилось')
    card, _ = selection.candidate_card(db, data, body.card)
    matches = selection.directory_matches(db, data, card)
    if body.supplier_id:
        supplier = research.row(db, Supplier, data.tenant, body.supplier_id)
        db.refresh(supplier, with_for_update=True)
        if supplier.status in selection.BLOCKED or any(
                m.reason == 'registration' and m.id != supplier.id for m in matches):
            raise HTTPException(422, 'Карточка заблокирована или не совпадает регистрационный номер')
    else:
        if not body.card or any(m.reason in ('registration', 'name') for m in matches):
            raise HTTPException(422, 'Проверьте реквизиты и выберите существующую карточку при совпадении')
        terms, target = data.terms, data.target
        factor = selection.compare.quantity_factor(terms)
        tiers = [tier for tier in terms.tiers if factor and target.units % factor == 0 and
                 selection.compare.validate_tier(tier, target.units // factor) is None]
        if len(tiers) != 1 or terms.lead_days is None or terms.lead_days > 365:
            raise HTTPException(422, 'В КП нужны срок поставки и применимый тариф с МОК и кратностью')
        supplier = selection.discovery.create_manufacturer(db, user, data.candidate, name=card.name, country=card.country,
            legal_id=card.legal_id, lead_days=terms.lead_days, moq=tiers[0].moq * factor, pack_size=tiers[0].multiple * factor,
            conditions_source=f'Подтверждённое КП {data.offer.id} для пробной партии', confirmed=True)
    selection.attach_candidate(db, user, data, supplier)


def prepare_trial(db, user, body, identity):
    tenant = user['tenant_id']
    sample = research.row(db, SupplierSample, tenant, identity)
    link = link_for(db, tenant, sample.id)
    if not link or link.kind != 'trial':
        raise HTTPException(422, 'Укажите образец пробной партии')
    data = selection.source(db, user, link.offer_id)
    if link.order_id:
        raise HTTPException(409, 'У пробной партии уже есть заказ')
    if data.plan and (not data.plan.confirmed_by or data.plan.launched_on):
        raise HTTPException(422, 'Пробная партия требует подтверждённую смету до старта продаж')
    if (body.sku_id, body.supplier_id, body.quantity, money(body.unit_cost * body.quantity)) != (
            data.sku.id if data.sku else None, data.candidate.supplier_id, sample.quantity, link.amount):
        raise HTTPException(422, 'Заказ пробной партии должен соответствовать количеству и сумме запроса')
    if selection.source_issues(db, data) or not data.terms.valid_until or data.terms.valid_until < offers.today():
        raise HTTPException(422, 'Нужно действующее подтверждённое КП на пробную партию')
    return link


def fund_trial(db, user, order, link):
    data = selection.source(db, user, link.offer_id)
    if selection.source_issues(db, data) or not data.terms.valid_until or data.terms.valid_until < offers.today():
        raise HTTPException(422, 'КП пробной партии изменилось или просрочено')
    sample = research.row(db, SupplierSample, link.tenant_id, link.sample_id)
    if order.quantity != sample.quantity or money(order.quantity * order.unit_cost) != link.amount:
        raise HTTPException(422, 'Условия заказа пробной партии изменились')
    if not link.funded:
        claim(db, sample, sample.version)
        link.funded = True
        from ..domains.samples import record
        record(db, sample, user, 'funded')
        platform_tasks.assortment_milestone(db, user, sample.id, 'pp3_sample_request', 'Отследить пробную партию',
                                           'buyer', None, None, sample_href(sample.id))
