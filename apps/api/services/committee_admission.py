"""Idea intake, human reviews, and the versioned admission queue."""
from sqlalchemy import select

from ..committee_models import CommitteeCase, CommitteeCondition, CommitteeDecision, CommitteeItem, CommitteeSnapshot
from ..models import now
from ..security import effective_roles, permissions
from ..workspace_models import Idea
from . import committee_material as material
from .audit import log
from .committee_common import denied, get, invalid, need, pilot_enabled, rows, stale, version
from .operations import claim, exception_task, resolve_task
from .sla import utc


def case_for(db, idea, lock=False):
    query = rows(CommitteeCase, idea.tenant_id).where(CommitteeCase.idea_id == idea.id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return db.scalar(query)


def enroll(db, user, idea):
    if idea.status not in ('draft', 'committee'):
        invalid('В комитет можно передать черновик или идею, ожидающую рассмотрения')
    idea.committee_managed = True
    case = CommitteeCase(tenant_id=idea.tenant_id, idea_id=idea.id, idea_version=idea.version,
                         owner_id=user['id'], state='triage_pending' if idea.status == 'committee' else 'draft')
    db.add(case)
    db.flush()
    log(db, user, 'committee.idea_enrolled', {'id': idea.id, 'case_id': case.id, 'idea_version': idea.version})
    return case


def enroll_new(db, user, idea):
    if pilot_enabled(idea.tenant_id):
        enroll(db, user, idea)


def is_head(user):
    return 'head' in effective_roles(user)


def triage(db, user, identity, body):
    idea = get(db, Idea, user['tenant_id'], identity, lock=True)
    case = case_for(db, idea, lock=True)
    version(case, body)
    if body.action == 'enroll':
        if not is_head(user):
            denied('Перенос идеи в новый процесс выполняет руководитель')
        if case:
            invalid('Идея уже ведётся через комитет')
        return enroll(db, user, idea).id
    if case is None:
        invalid('Сначала переведите идею в процесс комитета')
    if body.action == 'submit':
        submit(db, user, idea, case, body.reason)
    else:
        if not is_head(user):
            denied('Исследование утверждает руководитель')
        if case.state != 'triage_pending':
            invalid('Идея не ожидает предварительного утверждения')
        if body.action == 'approve':
            if not body.due_at or body.due_at <= now():
                invalid('Укажите будущий срок исследования')
            case.state, case.due_at = 'research_pending', body.due_at
            case.triage_at, case.triage_by = now(), user['id']
        else:
            if not body.reason:
                invalid('Укажите, что нужно доработать')
            case.state, idea.status = 'draft', 'draft'
        case.reason = body.reason
        case.version += 1
        resolve_task(db, idea.tenant_id, 'idea_committee_review', idea.id)
        log(db, user, 'committee.triage_' + body.action, {'id': idea.id, 'case_id': case.id,
            'version': case.version, 'idea_version': idea.version, 'reason': case.reason,
            'due_at': utc(case.due_at).isoformat() if case.due_at else None})
    return case.id


def submit(db, user, idea, case, reason):
    if case is None or case.state not in ('draft', 'rework'):
        invalid('Отправить можно черновик или возвращённую идею')
    research_review = case.triage_by and case.idea_version == idea.version
    case.state = 'research_pending' if research_review else 'triage_pending'
    if not research_review:
        case.owner_id = user['id']
    case.reason, idea.status = reason, 'committee'
    case.version += 1
    if not research_review:
        exception_task(db, idea.tenant_id, 'idea_committee_review', idea.id, 'Утвердить исследование: ' + idea.title, 'head')
    log(db, user, 'committee.idea_submitted', {'id': idea.id, 'case_id': case.id, 'version': case.version,
                                               'idea_version': idea.version})


def legacy_transition(db, user, idea, body):
    if body.action != 'submit':
        invalid('Для этой идеи решение принимается через ассортиментный комитет')
    need(user, 'ideas.write')
    if idea.version != body.version:
        stale()
    submit(db, user, idea, case_for(db, idea, lock=True), body.reason)


def before_edit(db, user, idea):
    case = case_for(db, idea, lock=True)
    if case is None or case.state in ('approved', 'rejected'):
        invalid('После решения комитета требуется новая идея')
    need(user, 'ideas.write')
    return case


def after_edit(db, user, idea, case):
    # Active rounds retain the frozen materials and votes. At the next meeting action
    # the outdated round is postponed, without overriding the new draft.
    case.state, case.idea_version = 'draft', idea.version
    case.reviews, case.research_ref, case.snapshot_id = {}, None, None
    case.triage_by, case.triage_at, case.due_at = None, None, None
    case.filter_result, case.admitted_at = None, None
    case.reason = 'Идея изменена. Подготовьте материалы новой версии'
    case.version += 1
    idea.status = 'draft'
    resolve_task(db, idea.tenant_id, 'idea_committee_review', idea.id)
    log(db, user, 'committee.material_invalidated', {'id': idea.id, 'case_id': case.id,
        'version': case.version, 'idea_version': idea.version})


def review(db, user, identity, body, kind):
    need(user, 'committee.' + kind + '_review')
    idea = get(db, Idea, user['tenant_id'], identity, lock=True)
    case = case_for(db, idea, lock=True)
    version(case, body)
    if case is None or case.state not in ('research_pending', 'rework', 'eligible'):
        invalid('Идея не находится на исследовании')
    if db.scalar(rows(CommitteeItem, idea.tenant_id).where(
            CommitteeItem.case_id == case.id, CommitteeItem.state.in_(('scheduled', 'open')))):
        invalid('Сначала снимите устаревший пункт с повестки')
    run = material.current_research(db, idea)
    if run is None or run.id != body.research_ref:
        stale('Выберите последний успешный отчёт по текущей версии идеи')
    material.research_report(run)
    if kind == 'finance':
        pairs = {(s.channel, s.scenario) for s in body.scenarios}
        if len(pairs) != len(body.scenarios):
            invalid('Сценарий по одному каналу указан дважды')
        if body.confirmed and {channel for channel, _ in pairs} != {c for c, scenario in pairs if scenario == 'base'}:
            invalid('На каждый заявленный канал нужен базовый сценарий')
    if kind == 'market':
        if body.planned_units and not body.forecast_basis:
            invalid('Укажите источник плана продаж')
        for channel in {key.split(':', 1)[0] for key in body.planned_units}:
            values = [body.planned_units[f'{channel}:{days}'] for days in (30, 60, 90)
                      if f'{channel}:{days}' in body.planned_units]
            if values != sorted(values):
                invalid('Накопительный прогноз продаж не может уменьшаться')
        pairs = {(a.sku_id, a.channel) for a in body.analogs}
        if len(pairs) != len(body.analogs):
            invalid('Аналог по одному каналу указан дважды')
        from ..models import SKU
        for analog in body.analogs:
            get(db, SKU, idea.tenant_id, analog.sku_id)
    data = body.model_dump(mode='json', exclude={'request_key', 'expected_version'})
    # Stored as a valid command-shaped payload so future versions can decode the complete evidence.
    case.reviews = {**case.reviews, kind: {**data, 'request_key': body.request_key,
        'expected_version': body.expected_version, 'author': user['id'], 'recorded_at': now().isoformat()}}
    case.research_ref = run.id
    case.state, case.filter_result, case.snapshot_id, case.admitted_at = 'research_pending', None, None, None
    case.version += 1
    log(db, user, 'committee.' + kind + '_review', {'id': idea.id, 'case_id': case.id, 'version': case.version,
                                                    'research_ref': run.id})
    return case.id


def rework_task(db, case, title, due_at=None):
    task = exception_task(db, case.tenant_id, 'committee_rework', case.idea_id, 'Доработать идею: ' + title, 'product_manager')
    if due_at:
        task.due_at = due_at
        task.sla_snapshot = {}
    from ..workspace_models import Employee
    employee_id = db.scalar(select(Employee.id).where(Employee.tenant_id == case.tenant_id,
        Employee.subject == case.owner_id, Employee.active.is_(True)))
    if employee_id:
        task.assignee_id = employee_id


def filter_case(db, user, identity, body):
    need(user, 'committee.filter')
    idea = get(db, Idea, user['tenant_id'], identity, lock=True)
    case = case_for(db, idea, lock=True)
    version(case, body)
    if case is None or case.state not in ('research_pending', 'rework', 'eligible'):
        invalid('Идея не готова к проверке допуска')
    if db.scalar(rows(CommitteeItem, idea.tenant_id).where(
            CommitteeItem.case_id == case.id, CommitteeItem.state.in_(('scheduled', 'open')))):
        invalid('Сначала снимите пункт с повестки')
    if body.outcome == 'pass':
        run = material.current_research(db, idea)
        material.research_report(run)
        snapshot = material.build(db, idea, case, run)
        case.state, case.admitted_at, case.snapshot_id = 'eligible', now(), snapshot.id
        case.research_ref = run.id
        idea.status = 'committee'
        resolve_task(db, idea.tenant_id, 'committee_rework', idea.id)
    elif body.outcome == 'rework':
        if not body.due_at or body.due_at <= now():
            invalid('Укажите будущий срок доработки')
        case.state, case.due_at = 'rework', body.due_at
        case.snapshot_id, case.admitted_at = None, None
        idea.status = 'draft'
        rework_task(db, case, idea.title, body.due_at)
    else:
        claim(db, idea, idea.version)
        case.state, case.idea_version = 'rejected', idea.version
        case.snapshot_id, case.admitted_at = None, None
        idea.status, idea.reason = 'rejected', body.reason
        resolve_task(db, idea.tenant_id, 'committee_rework', idea.id)
    case.filter_result, case.reason = body.outcome, body.reason
    case.version += 1
    log(db, user, 'committee.filter_' + body.outcome, {'id': idea.id, 'case_id': case.id, 'version': case.version,
        'idea_version': idea.version, 'snapshot_id': case.snapshot_id, 'reason': body.reason})
    if case.state == 'eligible':
        from .committee_meetings import ensure_weekly_draft
        ensure_weekly_draft(db, user)
    return case.id


def case_view(db, user, idea, case=None, *, with_preview=False):
    grants = permissions(user)
    if case is None and idea.committee_managed:
        case = case_for(db, idea)
    active = bool(case and case.state not in ('approved', 'rejected'))
    run = material.current_research(db, idea) if active else None
    changed = bool(active and case.research_ref and (not run or run.id != case.research_ref))
    changed = changed or bool(case and case.reason == 'Идея изменена. Подготовьте материалы новой версии')
    reviews = {kind: review for kind, review in case.reviews.items()
               if run and review['research_ref'] == run.id} if case else {}
    researching = case and case.state in ('research_pending', 'rework', 'eligible')
    editable = active and 'ideas.write' in grants
    preview = material.review_preview(run, user) if run and with_preview else None
    research_reason = None
    if active and run is None:
        research_reason = 'Нет успешного отчёта IR23 по текущей версии идеи'
    elif run and with_preview and preview is None:
        research_reason = 'Отчёт IR23 неполный или имеет неподдерживаемую схему'
    usable_research = run and (preview is not None or not with_preview)
    return {
        'concept': idea.concept if editable else None, 'category': idea.category if editable else None,
        'audience': idea.audience if editable else None, 'can_edit': editable,
        'idea_id': idea.id, 'title': idea.title, 'idea_version': idea.version, 'managed': idea.committee_managed,
        'case_id': case.id if case else None,
        'version': case.version if case else 0, 'state': case.state if case else idea.status,
        'owner_id': case.owner_id if case else None, 'triage_by': case.triage_by if case else None,
        'due_at': utc(case.due_at) if case and case.due_at else None, 'filter_result': case.filter_result if case else None,
        'reason': case.reason if case else '', 'changed': changed, 'research_ref': run.id if run else None,
        'research_at': utc(run.finished_at or run.created_at) if run else None,
        'research_preview': preview, 'research_reason': research_reason,
        'market_review': material.review_view(reviews.get('market')),
        'finance_review': material.review_view(reviews.get('finance'), 'finance.read' in grants, True),
        'can_manage': is_head(user) and 'ideas.write' in grants and idea.status in ('draft', 'committee'),
        'can_submit': bool(case and case.state in ('draft', 'rework') and 'ideas.write' in grants),
        'can_triage': bool(case and case.state == 'triage_pending' and is_head(user) and 'ideas.write' in grants),
        'can_market_review': bool(researching and usable_research and 'committee.market_review' in grants),
        'can_finance_review': bool(researching and usable_research and 'committee.finance_review' in grants),
        'can_filter': bool(researching and 'committee.filter' in grants),
    }


def current_queue(db, tenant):
    pairs = db.execute(select(CommitteeCase, Idea).join(Idea, Idea.id == CommitteeCase.idea_id).where(
        CommitteeCase.tenant_id == tenant, Idea.tenant_id == tenant, CommitteeCase.state == 'eligible',
        CommitteeCase.idea_version == Idea.version).order_by(CommitteeCase.admitted_at, CommitteeCase.id))
    pairs = list(pairs)
    for case, idea in pairs:
        snapshot = get(db, CommitteeSnapshot, tenant, case.snapshot_id)
        if material.research_unchanged(db, idea, snapshot):
            yield case, idea


def launch_guard(db, user, idea_id, stage='before_sku', *, supplier_check=False):
    tenant = user['tenant_id']
    idea = get(db, Idea, tenant, idea_id)
    if not idea.committee_managed:
        return
    case = case_for(db, idea)
    decision = db.scalar(rows(CommitteeDecision, tenant).where(CommitteeDecision.case_id == case.id,
        CommitteeDecision.idea_version_after == idea.version, CommitteeDecision.outcome == 'introduce')) if case else None
    if decision is None or case.state != 'approved':
        stale('Для запуска нужно решение комитета «Вводим» по текущей версии идеи')
    stages = ['before_sku', 'before_purchase', 'before_sales']
    applicable = stages[:stages.index(stage) + 1]
    conditions = list(db.scalars(rows(CommitteeCondition, tenant).where(CommitteeCondition.decision_id == decision.id)))
    from .committee_launch import local_today
    today = str(local_today(db, tenant))
    if any(c.requirement['stage'] in applicable
           and not (supplier_check and c.requirement.get('supplier_rule'))
           and (c.status != 'verified' or
           ((c.evidence or {}).get('valid_until') and c.evidence['valid_until'] < today)) for c in conditions):
        stale('Для этого этапа нужны действующие подтверждения условий решения')
    return decision


INTAKE_PERMISSIONS = frozenset({'committee.manage', 'committee.filter', 'committee.market_review', 'committee.finance_review'})


def can_review_intake(user):
    return bool(INTAKE_PERMISSIONS & permissions(user))


def visible_case(db, user, idea_id):
    idea = get(db, Idea, user['tenant_id'], idea_id)
    if 'ideas.read' not in permissions(user) and not (idea.committee_managed and can_review_intake(user)):
        from fastapi import HTTPException
        raise HTTPException(404, 'Идея не найдена')
    return case_view(db, user, idea, with_preview=True)


def intake(db, user):
    if not can_review_intake(user):
        denied()
    pairs = list(db.execute(select(CommitteeCase, Idea).join(Idea, Idea.id == CommitteeCase.idea_id).where(
        CommitteeCase.tenant_id == user['tenant_id'], Idea.tenant_id == user['tenant_id'],
        CommitteeCase.state.in_(('triage_pending', 'research_pending', 'rework')))
        .order_by(CommitteeCase.updated_at.desc()).limit(100)))
    return [case_view(db, user, idea, case) for case, idea in pairs]


def edit_concept(db, user, identity, body):
    idea = get(db, Idea, user['tenant_id'], identity, lock=True)
    if not idea.committee_managed:
        invalid('Идея не ведётся через комитет')
    case = before_edit(db, user, idea)
    version(case, body)
    if all(getattr(idea, key) == getattr(body, key) for key in ('title', 'concept', 'category', 'audience')):
        invalid('Измените концепцию идеи')
    claim(db, idea, idea.version)
    for key in ('title', 'concept', 'category', 'audience'):
        setattr(idea, key, getattr(body, key))
    after_edit(db, user, idea, case)
    return case.id
