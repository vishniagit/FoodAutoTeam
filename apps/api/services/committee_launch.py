"""Launch workflow and purchase controls for versioned committee decisions."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, or_, select

from ..committee_launch_models import LaunchExpense, LaunchMilestone, LaunchOverage, LaunchPlan
from ..committee_models import CommitteeCase, CommitteeDecision, CommitteeItem, CommitteeMember
from ..discovery_models import DevelopmentDossier
from ..models import Approval, Audit, Task, now
from ..opex_models import OpexEntry
from ..security import effective_roles, permissions
from ..sku_launch_models import SKULaunchRequest
from ..supplier_selection_models import SupplierSampleSourcing, SupplierSelectionDecision
from ..workspace_models import Idea, PurchaseOrder
from . import approval_gates, cash_ledger, platform_tasks
from .audit import log
from .committee_common import denied, get, invalid, need, rows, staff, stale, timezone, version
from .operations import money
from .role_policies import bases_for_codes
from .sku_launch import digest
from .sla import deadline_for_task, utc, workday_minutes

ARTICLES = {'samples': 'Образцы', 'design': 'Дизайн', 'documents': 'Документы', 'batch': 'Партия',
            'logistics': 'Логистика', 'promotion': 'Стартовое продвижение'}
MILESTONES = {
    'sku': ('ТЗ и SKU', 'product_manager', 2),
    'sample': ('Поставщик и образец', 'buyer', 5),
    'packaging': ('Упаковка и требования', 'designer', 7),
    'documents': ('Документы и требования качества', 'logistician', 5),
    'card': ('Карточка', 'marketplace_manager', 10),
    'purchase': ('Первая закупка, приёмка и старт продаж', 'buyer', None),
    **{f'review_{days}': (f'Сверка {days} дней', 'product_manager', None) for days in (30, 60, 90)},
}
ORDER_STATES = ('approved', 'in_transit', 'received')
OVERAGE = 'launch_budget_overage'


def local_today(db, tenant):
    return now().astimezone(ZoneInfo(timezone(db, tenant))).date()


def href(plan_id, kind=None):
    return '/new-products?tab=committee&launch=' + quote(plan_id, safe='') + (
        '&milestone=' + quote(kind, safe='') if kind else '')


def launch_request(db, plan):
    model = SKULaunchRequest
    return db.scalar(rows(model, plan.tenant_id).where(model.idea_id == plan.idea_id, model.idea_version == plan.idea_version))


def assigned_person(db, people, tenant, role, preferred=None):
    matches = [person for person in people.values() if role in bases_for_codes(db, tenant, person.roles)]
    if preferred and any(person.id == preferred for person in matches):
        return people[preferred]
    return matches[0] if len(matches) == 1 else None


def create_plan(db, user, idea, decision, meeting, snapshot):
    from .committee_launch_reviews import decision_forecast
    plan = LaunchPlan(tenant_id=idea.tenant_id, decision_id=decision.id, idea_id=idea.id, idea_version=idea.version,
                      forecast=decision_forecast(snapshot.content))
    db.add(plan)
    db.flush()
    people = staff(db, plan.tenant_id)
    case = get(db, CommitteeCase, plan.tenant_id, decision.case_id)
    seats = {member.employee_id for member in db.scalars(rows(CommitteeMember, plan.tenant_id).where(
        CommitteeMember.meeting_id == meeting.id))}
    secretary = next((person for person in people.values() if person.subject == meeting.secretary_subject), None)
    secretary_roles = bases_for_codes(db, plan.tenant_id, secretary.roles) if secretary else set()
    queue = next((role for role in ('product_manager', 'head', 'admin', 'buyer', 'finance', 'analyst',
                                  'marketplace_manager', 'designer', 'logistician') if role in secretary_roles), 'head')
    zone = ZoneInfo(meeting.timezone)
    instant = utc(decision.created_at)
    day = instant.astimezone(zone).date()
    for kind, (title, role, offset) in MILESTONES.items():
        preferred = next((p.id for p in people.values() if p.subject == case.owner_id), None) if role == 'product_manager' else None
        selected = assigned_person(db, people, plan.tenant_id, role, preferred)
        if not selected:
            selected = assigned_person(db, {key: p for key, p in people.items() if key in seats}, plan.tenant_id, role)
        due = None
        if kind == 'sku':
            deadline, _ = deadline_for_task(db, plan.tenant_id, instant, 2 * workday_minutes(db, plan.tenant_id))
            due = deadline.astimezone(zone).date()
        elif offset is not None:
            due = day + timedelta(days=offset)
        task = platform_tasks.assortment_milestone(db, user, plan.id, kind, f'{title} · {idea.title}',
            role if selected else queue, selected.id if selected else None, task_deadline(db, plan, due), href(plan.id, kind))
        db.add(LaunchMilestone(tenant_id=plan.tenant_id, plan_id=plan.id, kind=kind, role=role,
                               assignee_id=selected.id if selected else None, due_on=due, task_id=task.id))
    log(db, user, 'committee.launch_created', {'id': plan.id, 'decision_id': decision.id, 'idea_id': idea.id})
    return plan


def task_deadline(db, plan, day):
    return utc(datetime.combine(day, time(18), ZoneInfo(timezone(db, plan.tenant_id)))) if day else None


def plan_for_idea(db, tenant, idea_id, idea_version=None, lock=False):
    query = rows(LaunchPlan, tenant).where(LaunchPlan.idea_id == idea_id)
    if idea_version is not None:
        query = query.where(LaunchPlan.idea_version == idea_version)
    query = query.order_by(LaunchPlan.idea_version.desc()).limit(1)
    return db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)


def accessible(db, user, identity, lock=False):
    from .committee_meetings import access
    from ..committee_models import CommitteeMeeting
    need(user, 'committee.read')
    plan = get(db, LaunchPlan, user['tenant_id'], identity, lock=lock)
    decision = get(db, CommitteeDecision, plan.tenant_id, plan.decision_id)
    item = get(db, CommitteeItem, plan.tenant_id, decision.item_id)
    meeting = get(db, CommitteeMeeting, plan.tenant_id, item.meeting_id)
    try:
        access(db, user, meeting)
    except HTTPException as error:
        if error.status_code != 404:
            raise
        people = staff(db, plan.tenant_id)
        own = [p.id for p in people.values() if p.subject == user['id']]
        milestones = db.scalars(rows(LaunchMilestone, plan.tenant_id).where(LaunchMilestone.plan_id == plan.id))
        if not (any(m.assignee_id in own or (not m.assignee_id and owns_milestone(db, user, m)) for m in milestones)
                or 'committee.finance_review' in permissions(user)):
            raise
    return plan, item


def owns_milestone(db, user, milestone):
    if milestone.assignee_id:
        person = staff(db, milestone.tenant_id).get(milestone.assignee_id)
        return bool(person and person.subject == user['id'])
    task = get(db, Task, milestone.tenant_id, milestone.task_id)
    return task.role in effective_roles(user)


def set_milestone(db, user, plan, kind, *, status=None, due=None, change_due=False, assign_initial_due=False, reason='', reopen=False):
    from .task_transitions import change_status
    row = db.scalar(rows(LaunchMilestone, plan.tenant_id).where(LaunchMilestone.plan_id == plan.id,
                                                               LaunchMilestone.kind == kind))
    if not row or (row.status == 'done' and not reopen):
        return
    change_due = change_due or (assign_initial_due and row.due_on is None)
    if not change_due and (status is None or status == row.status):
        return
    if status is not None:
        row.status = status
    if change_due:
        row.due_on = due
        row.reason = reason
    task = get(db, Task, plan.tenant_id, row.task_id, lock=True)
    task.due_at = task_deadline(db, plan, row.due_on)
    target = {'done': 'done', 'in_progress': 'in_progress'}.get(row.status, 'open')
    if task.status != target:
        change_status(db, task, task.version, target, mode='domain_condition', source_kind=task.source, actor=user['id'])
    elif change_due:
        task.version += 1
    row.version += 1
    log(db, user, 'committee.launch_milestone', {'id': row.id, 'plan_id': plan.id, 'kind': kind, 'status': row.status,
        'due_on': str(row.due_on) if row.due_on else None, 'reason': reason, 'version': row.version})


def edit_milestone(db, user, plan, kind, body):
    milestone = db.scalar(rows(LaunchMilestone, plan.tenant_id).where(
        LaunchMilestone.plan_id == plan.id, LaunchMilestone.kind == kind))
    if not milestone:
        raise HTTPException(404, 'Веха не найдена')
    if not owns_milestone(db, user, milestone):
        denied('Веху ведёт назначенный ответственный')
    version(milestone, body)
    if milestone.status == 'done':
        stale('Веха уже выполнена')
    change_due = 'due_on' in body.model_fields_set
    if body.status == 'done' and (kind in ('sku', 'purchase') or kind.startswith('review_')):
        invalid('Завершите этап в связанном процессе')
    if body.status == 'done' and kind == 'sample':
        from ..committee_models import CommitteeCondition
        structured = any((c.requirement.get('supplier_rule') or {}).get('kind') == 'sample_accepted'
                         for c in db.scalars(rows(CommitteeCondition, plan.tenant_id).where(
                             CommitteeCondition.decision_id == plan.decision_id)))
        active = db.scalar(rows(SupplierSelectionDecision, plan.tenant_id).where(
            SupplierSelectionDecision.plan_id == plan.id, SupplierSelectionDecision.is_current.is_(True)))
        if structured or active:
            invalid('Завершите проверку образца и выбор поставщика в карточке идеи')
    if not change_due and body.status is None:
        invalid('Укажите изменение вехи')
    set_milestone(db, user, plan, kind, status=body.status, due=body.due_on, change_due=change_due, reason=body.reason)


def can_estimate(user):
    return bool(permissions(user) & {'committee.manage', 'committee.finance_review', 'committee.filter'})


def can_confirm(user):
    return 'finance' in effective_roles(user) and 'committee.finance_review' in permissions(user)


def edit_estimate(db, user, plan, body):
    if not can_estimate(user):
        denied()
    version(plan, body)
    limits = {k: str(money(v)) for k, v in body.limits.items()}
    estimate = {'limits': limits, 'basis': body.basis}
    if plan.estimate == estimate:
        return
    plan.estimate = estimate
    plan.estimate_version += 1
    plan.confirmed_by = plan.confirmed_at = None
    plan.version += 1
    log(db, user, 'committee.launch_estimate', {'id': plan.id, 'estimate_version': plan.estimate_version, **estimate})


def confirm_estimate(db, user, plan, body):
    if not can_confirm(user):
        denied('Смету подтверждает финансист')
    version(plan, body)
    if not plan.estimate:
        invalid('Сначала заполните смету')
    if plan.confirmed_by:
        return
    plan.confirmed_by, plan.confirmed_at = user['id'], now()
    plan.version += 1
    log(db, user, 'committee.launch_estimate_confirmed', {'id': plan.id, 'estimate_version': plan.estimate_version})


def eligible_cash(db, tenant):
    # Keep payroll and operations with a private history out of the shared launch budget.
    return cash_ledger.visible_query(db, {'tenant_id': tenant, 'id': 'system:launch', 'demo': True}).where(
        OpexEntry.direction == 'out', OpexEntry.planned.is_(False), OpexEntry.review.is_(False),
        OpexEntry.kind.not_in(('salary', 'transfer')), OpexEntry.amount > 0)


def expense_options(db, user, plan, search):
    if not can_confirm(user):
        denied('Фактические расходы связывает финансист')
    from .search import contains_text
    query = eligible_cash(db, plan.tenant_id).where(~rows(LaunchExpense, plan.tenant_id)
        .where(LaunchExpense.source_id == OpexEntry.id).exists())
    if search.strip():
        query = query.where(contains_text(db, (OpexEntry.id, OpexEntry.category, OpexEntry.counterparty, OpexEntry.note), search.strip()))
    return [{'id': entry.id, 'day': entry.day, 'amount': str(money(entry.amount)),
             'label': ' · '.join(filter(None, (entry.category, entry.counterparty))) or 'Расход'}
            for entry in db.scalars(query.order_by(OpexEntry.day.desc(), OpexEntry.id).limit(50))]


def order_rows(db, plan, through=None):
    request = launch_request(db, plan)
    if not request or not request.sku_id:
        return []
    decision = get(db, CommitteeDecision, plan.tenant_id, plan.decision_id)
    launch_id = Audit.detail['launch_plan_id'].as_string()
    approval = rows(Audit, plan.tenant_id).where(
        Audit.action == 'purchase.changed', Audit.detail['action'].as_string() == 'approve',
        Audit.detail['id'].as_string() == PurchaseOrder.id, Audit.created_at >= utc(decision.created_at),
        # AK12 approvals did not record a plan. Their SKU is bound to the versioned launch request.
        or_(launch_id == plan.id, launch_id.is_(None)),
    )
    end_dates = [day for day in (plan.launched_on, through + timedelta(days=1) if through else None) if day is not None]
    if end_dates:
        zone = ZoneInfo(timezone(db, plan.tenant_id))
        cutoff = utc(datetime.combine(min(end_dates), time.min, zone))
        approval = approval.where(Audit.created_at < cutoff)
    eligible = and_(PurchaseOrder.status.in_(ORDER_STATES), approval.exists())
    if plan.launched_on is None and through is None:
        eligible = or_(eligible, and_(PurchaseOrder.status == 'draft', PurchaseOrder.created_at >= utc(decision.created_at)))
    return list(db.scalars(rows(PurchaseOrder, plan.tenant_id).where(
        PurchaseOrder.sku_id == request.sku_id, eligible).order_by(PurchaseOrder.id)))


def add_expense(db, user, plan, body):
    if not can_confirm(user):
        denied('Фактические расходы связывает финансист')
    version(plan, body)
    source = db.scalar(eligible_cash(db, plan.tenant_id).where(OpexEntry.id == body.source_id).with_for_update())
    if not source:
        raise HTTPException(404, 'Подтверждённый расход не найден в журнале')
    if body.order_id:
        link = db.scalar(rows(SupplierSampleSourcing, plan.tenant_id).where(SupplierSampleSourcing.order_id == body.order_id))
        article = 'samples' if link else 'batch'
        if body.article != article or not any(o.id == body.order_id and o.status in ORDER_STATES for o in order_rows(db, plan)):
            invalid(f'Укажите согласованный заказ этого запуска для статьи «{ARTICLES[article]}»')
    if db.scalar(rows(LaunchExpense, plan.tenant_id).where(LaunchExpense.source_id == source.id)):
        stale('Расход уже связан с запуском')
    db.add(LaunchExpense(tenant_id=plan.tenant_id, plan_id=plan.id, article=body.article,
                         source_id=source.id, order_id=body.order_id))
    plan.version += 1
    log(db, user, 'committee.launch_expense_linked', {'id': plan.id, 'article': body.article,
        'source_id': source.id, 'source_version': source.version, 'order_id': body.order_id})


def budget(db, plan, candidate=None, through=None, *, sample_candidate=None, batch_probe=Decimal(0)):
    orders = order_rows(db, plan, through)
    committed = {o.id: o for o in orders if o.status in ORDER_STATES or (candidate and o.id == candidate.id)}
    sourcing = list(db.scalars(rows(SupplierSampleSourcing, plan.tenant_id).where(
        SupplierSampleSourcing.plan_id == plan.id).order_by(SupplierSampleSourcing.id)))
    sample_orders = {item.order_id for item in sourcing if item.order_id}
    samples = [item for item in sourcing if item.kind == 'sample' and
               (item.funded or (sample_candidate and sample_candidate.id == item.id)) and
               (through is None or utc(item.created_at).astimezone(ZoneInfo(timezone(db, plan.tenant_id))).date() <= through)]
    query = eligible_cash(db, plan.tenant_id).add_columns(LaunchExpense).join(LaunchExpense,
        (LaunchExpense.source_id == OpexEntry.id) & (LaunchExpense.tenant_id == OpexEntry.tenant_id)
    ).where(LaunchExpense.plan_id == plan.id).order_by(OpexEntry.id)
    if through is not None:
        query = query.where(OpexEntry.day <= through)
    expenses = list(db.execute(query))
    actual, paid, gross, exposure = (defaultdict(Decimal) for _ in range(4))
    for cash, link in expenses:
        actual[link.article] += cash.amount
        if link.order_id in committed:
            paid[link.order_id] += cash.amount
    for order in committed.values():
        article = 'samples' if order.id in sample_orders else 'batch'
        amount = order.quantity * order.unit_cost
        gross[article] += amount
        exposure[article] += max(amount - paid[order.id], Decimal(0))
    sample_total = sum((item.amount for item in samples), Decimal(0))
    gross['samples'] += sample_total
    # Expenses tagged to a trial order were already netted against that order.
    unlinked_sample_actual = sum((cash.amount for cash, link in expenses
                                  if link.article == 'samples' and not link.order_id), Decimal(0))
    exposure['samples'] += max(sample_total - unlinked_sample_actual, Decimal(0))
    exposure['batch'] += batch_probe
    lines = []
    for key, label in ARTICLES.items():
        limit = plan.estimate.get('limits', {}).get(key)
        value = actual.get(key)
        total = (value or Decimal(0)) + exposure[key]
        lines.append({'article': key, 'label': label, 'limit': limit,
            'committed': str(money(gross[key])) if gross[key] else None,
            'actual': str(money(value)) if value is not None else None,
            'excess': str(money(total - Decimal(limit))) if limit is not None and total > Decimal(limit) else None})
    identity = {'estimate_version': plan.estimate_version,
        'orders': [(o.id, o.quantity, str(o.unit_cost)) for o in committed.values()],
        'cash': [(c.id, c.version, str(c.amount), link.article, link.order_id) for c, link in expenses]}
    if samples or sample_orders:
        identity['samples'] = [(item.id, str(item.amount)) for item in samples]
        identity['trial_orders'] = sorted(order_id for order_id in sample_orders if order_id in committed)
    return lines, orders, expenses, digest(identity)


def latest_overage(db, plan, fingerprint=None):
    query = rows(LaunchOverage, plan.tenant_id).where(LaunchOverage.plan_id == plan.id,
                                                   LaunchOverage.estimate_version == plan.estimate_version)
    if fingerprint:
        query = query.where(LaunchOverage.fingerprint == fingerprint)
    return db.scalar(query.order_by(LaunchOverage.created_at.desc(), LaunchOverage.id.desc()).limit(1))


def overage_current(db, row):
    plan = db.get(LaunchPlan, row.plan_id)
    if plan is None or plan.tenant_id != row.tenant_id or plan.estimate_version != row.estimate_version or not plan.confirmed_by:
        return False
    identity = row.details.get('order_id')
    candidate = next((o for o in order_rows(db, plan) if o.id == identity), None) if identity else None
    sample_id = row.details.get('sample_id')
    sample = db.scalar(rows(SupplierSampleSourcing, plan.tenant_id).where(
        SupplierSampleSourcing.id == sample_id, SupplierSampleSourcing.plan_id == plan.id)) if sample_id else None
    return ((not identity or candidate is not None) and (not sample_id or sample is not None)
            and budget(db, plan, candidate, sample_candidate=sample)[-1] == row.fingerprint)


def can_request_overage(user):
    return can_estimate(user) or 'procurement.order.write' in permissions(user)


def request_overage(db, user, plan, body):
    if not can_request_overage(user):
        denied()
    version(plan, body)
    if not plan.confirmed_by:
        stale('Сначала подтвердите смету')
    candidate = next((o for o in order_rows(db, plan) if o.id == body.order_id and o.status == 'draft'), None)
    if body.order_id and not candidate:
        raise HTTPException(404, 'Черновик заказа этого запуска не найден')
    request_exposure(db, user, plan, candidate=candidate, reason=body.reason)


def request_exposure(db, user, plan, *, candidate=None, sample=None, reason):
    lines, _, _, fingerprint = budget(db, plan, candidate, sample_candidate=sample)
    extra = {line['article']: line['excess'] for line in lines if line['excess'] is not None}
    if not extra:
        invalid('По текущим основаниям перерасхода нет')
    previous = latest_overage(db, plan, fingerprint)
    if previous:
        approval = approval_for(db, previous)
        if approval and approval.status in ('pending', 'approved') and approval_gates.binding_current(db, approval, previous):
            return
    idea = get(db, Idea, plan.tenant_id, plan.idea_id)
    row = LaunchOverage(tenant_id=plan.tenant_id, plan_id=plan.id, estimate_version=plan.estimate_version,
        fingerprint=fingerprint, amount=sum(map(Decimal, extra.values())),
        details={'order_id': candidate.id if candidate else None, 'sample_id': sample.id if sample else None,
                 'decision_id': plan.decision_id, 'excess': extra, 'reason': reason},
        title=('Перерасход запуска · ' + idea.title)[:200])
    db.add(row)
    db.flush()
    amounts = ', '.join(f'{ARTICLES[key]} +{value} ₽' for key, value in extra.items())
    approval_gates.request_required(db, user, OVERAGE, row, f'Смета №{plan.estimate_version} · {amounts}. {reason}')
    plan.version += 1
    log(db, user, 'committee.launch_overage_requested', {'id': row.id, 'plan_id': plan.id, 'details': row.details})


def approval_for(db, overage):
    return db.scalar(rows(Approval, overage.tenant_id).where(Approval.object_type == OVERAGE, Approval.object_id == overage.id))


def check_exposure(db, user, plan, action, candidate=None, *, sample=None):
    from ..approval_policy_models import ApprovalExecution
    lines, _, _, fingerprint = budget(db, plan, candidate, sample_candidate=sample)
    if not any(line['excess'] is not None for line in lines):
        return
    overage = latest_overage(db, plan, fingerprint)
    if not overage:
        stale('Перерасход бюджета запуска требует согласования руководителя')
    approval = approval_for(db, overage)
    if approval and approval_gates.binding_current(db, approval, overage) and db.scalar(rows(ApprovalExecution, plan.tenant_id).where(
            ApprovalExecution.approval_id == approval.id)):
        return
    approval_gates.consume_gate(db, user, OVERAGE, overage, action)


def plan_for_sku(db, user, sku_id, stage, *, candidate=None, authorize_spend=False, order=None, trial=None):
    from .committee_admission import launch_guard
    if not sku_id:
        return None
    tenant = user['tenant_id']
    request = db.scalar(rows(SKULaunchRequest, tenant).join(Idea, (Idea.id == SKULaunchRequest.idea_id) &
        (Idea.tenant_id == SKULaunchRequest.tenant_id)).where(SKULaunchRequest.sku_id == sku_id, Idea.committee_managed.is_(True)))
    if not request:
        return None
    plan = plan_for_idea(db, tenant, request.idea_id, request.idea_version, lock=True)
    if not plan:
        stale('Для товара нужен план запуска по решению комитета')
    if stage == 'before_purchase' and plan.launched_on:
        return plan
    decision = launch_guard(db, user, request.idea_id, stage, supplier_check=True)
    if not decision or decision.id != plan.decision_id:
        stale('План запуска относится к другой версии решения комитета')
    if not plan.confirmed_by:
        stale('Смету запуска должен подтвердить финансист')
    from .supplier_selection import check_purchase
    check_purchase(db, user, plan, stage, order or candidate, trial)
    if authorize_spend:
        check_exposure(db, user, plan, stage, candidate)
    return plan


def record_launch(db, user, plan, dossier, *, day_zero=None):
    if plan.launched_on:
        if plan.dossier_id != dossier.id:
            stale('Старт продаж уже подтверждён в другом досье')
        return
    plan.dossier_id = dossier.id
    plan.launched_on = day_zero or local_today(db, plan.tenant_id)
    plan.version += 1
    set_milestone(db, user, plan, 'purchase', status='done')
    for days in (30, 60, 90):
        set_milestone(db, user, plan, f'review_{days}', due=plan.launched_on + timedelta(days=days),
                      change_due=True, reason='Подтверждён старт продаж')
    log(db, user, 'committee.launch_started', {'id': plan.id, 'dossier_id': dossier.id, 'day_zero': str(plan.launched_on)})


def linked_screen(db, plan, kind, request, user):
    rights = permissions(user)
    idea = quote(plan.idea_id, safe='')
    if kind == 'sku' and {'ideas.read', 'catalog.read'} <= rights:
        return {'title': 'Заявка SKU', 'href': f'/new-products?kind=idea&selected={idea}'}
    if kind == 'sample' and rights & {'suppliers.read', 'procurement.read'}:
        return {'title': 'Поставщики', 'href': '/supply?tab=suppliers'}
    if kind == 'card' and 'mp_actions.read' in rights:
        suffix = f'?sku={quote(request.sku_id, safe="")}' if request and request.sku_id else ''
        return {'title': 'Фабрика карточек', 'href': '/factory' + suffix}
    if kind == 'purchase' and 'procurement.read' in rights:
        return {'title': 'Закупки', 'href': '/supply?tab=orders'}
    if kind in ('packaging', 'documents') and 'ideas.read' in rights:
        identity = plan.dossier_id
        if not identity and request and request.sku_id:
            dossier = db.scalar(rows(DevelopmentDossier, plan.tenant_id).where(DevelopmentDossier.sku_id == request.sku_id)
                                .order_by(DevelopmentDossier.updated_at.desc()).limit(1))
            identity = dossier.id if dossier else None
        suffix = '&kind=dossier&selected=' + quote(identity, safe='') if identity else ''
        return {'title': 'Досье разработки', 'href': '/new-products?tab=launch' + suffix}
    return None


def financial(user):
    return bool(permissions(user) & {'finance.read', 'procurement.order.write'}) or can_estimate(user)


def view(db, user, plan, item):
    from .committee_launch_reviews import allowed, reviews
    people = staff(db, plan.tenant_id)
    request = launch_request(db, plan)
    stored = {m.kind: m for m in db.scalars(rows(LaunchMilestone, plan.tenant_id).where(LaunchMilestone.plan_id == plan.id))}
    milestones = []
    for kind, (label, _, _) in MILESTONES.items():
        if kind not in stored:
            continue
        m = stored[kind]
        person = people.get(m.assignee_id)
        milestones.append({'kind': kind, 'label': label, 'status': m.status, 'role': m.role,
            'assignee': person.name if person else None, 'due_on': m.due_on, 'reason': m.reason, 'version': m.version,
            'can_edit': m.status != 'done' and owns_milestone(db, user, m), 'link': linked_screen(db, plan, kind, request, user)})
    budget_view = None
    if financial(user):
        lines, orders, expenses, _ = budget(db, plan)
        trial_ids = set(db.scalars(select(SupplierSampleSourcing.order_id).where(
            SupplierSampleSourcing.tenant_id == plan.tenant_id, SupplierSampleSourcing.plan_id == plan.id,
            SupplierSampleSourcing.order_id.is_not(None))))
        def order_basis(o):
            return {'id': o.id, 'amount': str(money(o.quantity * o.unit_cost)), 'article': 'samples' if o.id in trial_ids else 'batch',
                    'href': f'/supply?tab=orders&selected={quote(o.id, safe="")}', 'day': o.expected_on}
        overage = latest_overage(db, plan)
        approval = approval_for(db, overage) if overage else None
        if 'finance.read' in permissions(user):
            from .attention_rules import read
            from .explain.new_products import budget_attention
            from .explain.drill import mark
            settings = read(db, user)
            for line in lines:
                mark(line, budget_attention(settings, line))
        budget_view = {'estimate_version': plan.estimate_version, 'can_request_overage': can_request_overage(user), 'confirmed_by': plan.confirmed_by,
            'confirmed_at': plan.confirmed_at, 'basis': plan.estimate.get('basis'), 'lines': lines,
            'orders': [order_basis(o) for o in orders if o.status in ORDER_STATES],
            'draft_orders': [order_basis(o) for o in orders if o.status == 'draft'],
            'expenses': [{'id': source.id, 'amount': str(money(source.amount)), 'article': link.article, 'day': source.day,
                'href': f'/finance?tab=expenses&expense={quote(source.id, safe="")}', 'order_id': link.order_id}
                for source, link in expenses],
            'overage_id': approval.id if approval else None,
            'overage_status': (approval.status if overage_current(db, overage) else 'invalidated') if approval else None}
    from .supplier_selection import public_selection
    choices = list(db.scalars(rows(SupplierSelectionDecision, plan.tenant_id)
        .where(SupplierSelectionDecision.plan_id == plan.id, SupplierSelectionDecision.is_current.is_(True))
        .order_by(SupplierSelectionDecision.assignment)))
    return {'id': plan.id, 'idea_id': plan.idea_id, 'item_id': item.id, 'version': plan.version,
        'supplier_selections': [public_selection(db, row) for row in choices],
        'launched_on': plan.launched_on, 'as_of': local_today(db, plan.tenant_id), 'milestones': milestones,
        'budget': budget_view, 'reviews': reviews(db, plan, 'finance.read' in permissions(user)),
        'can_estimate': can_estimate(user), 'can_confirm': can_confirm(user), 'can_review': allowed(user)}


def myday(db, user):
    if 'committee.read' not in permissions(user):
        return []
    from .access_scope_guard import context_for_actor
    context = context_for_actor(user)
    if context.blocked or context.brands.mode != 'all' or context.categories.mode != 'all':
        return []
    tenant = user['tenant_id']
    own = [p.id for p in staff(db, tenant).values() if p.subject == user['id']]
    from sqlalchemy import and_, or_
    query = (rows(LaunchMilestone, tenant).join(Task, and_(Task.id == LaunchMilestone.task_id, Task.tenant_id == tenant))
             .join(LaunchPlan, and_(LaunchPlan.id == LaunchMilestone.plan_id, LaunchPlan.tenant_id == tenant))
             .join(CommitteeDecision, and_(CommitteeDecision.id == LaunchPlan.decision_id, CommitteeDecision.tenant_id == tenant))
             .add_columns(Task, CommitteeDecision.item_id)
             .where(LaunchMilestone.status != 'done', or_(~LaunchMilestone.kind.like('review_%'), LaunchPlan.launched_on.is_not(None)), or_(LaunchMilestone.assignee_id.in_(own),
                 and_(LaunchMilestone.assignee_id.is_(None), Task.role.in_(effective_roles(user)))))
             .order_by(LaunchMilestone.due_on.asc().nulls_last(), LaunchMilestone.id).limit(12))
    return [{'id': m.id, 'title': task.title, 'date': utc(task.due_at or task.created_at), 'href': href(m.plan_id, m.kind)}
            for m, task, item_id in db.execute(query)]


def reconcile_previous_decisions(db, user):
    """Recover AK12 decisions signed before this workflow was deployed."""
    from ..committee_models import CommitteeMeeting, CommitteeSnapshot
    from .operations import resolve_task
    tenant = user['tenant_id']
    plans = rows(LaunchPlan, tenant).where(LaunchPlan.decision_id == CommitteeDecision.id)
    pending = (rows(CommitteeDecision, tenant)
        .join(CommitteeCase, (CommitteeCase.id == CommitteeDecision.case_id) & (CommitteeCase.tenant_id == tenant))
        .join(Idea, (Idea.id == CommitteeCase.idea_id) & (Idea.tenant_id == tenant))
        .where(CommitteeDecision.outcome == 'introduce', ~plans.exists(), Idea.status == 'approved',
               Idea.version == CommitteeDecision.idea_version_after))
    for decision in db.scalars(pending.order_by(CommitteeDecision.created_at, CommitteeDecision.id).limit(25)):
        item = get(db, CommitteeItem, tenant, decision.item_id)
        case = get(db, CommitteeCase, tenant, decision.case_id)
        idea = get(db, Idea, tenant, case.idea_id)
        if idea.version != decision.idea_version_after or idea.status != 'approved':
            continue
        meeting = get(db, CommitteeMeeting, tenant, item.meeting_id)
        snapshot = get(db, CommitteeSnapshot, tenant, decision.snapshot_id)
        plan = create_plan(db, user, idea, decision, meeting, snapshot)
        request = launch_request(db, plan)
        for source in ('idea_sku_request', 'idea_supplier_search'):
            resolve_task(db, tenant, source, idea.id)
        if request and request.sku_id:
            set_milestone(db, user, plan, 'sku', status='done')
            dossiers = list(db.scalars(rows(DevelopmentDossier, tenant).where(
                DevelopmentDossier.sku_id == request.sku_id, DevelopmentDossier.stage == 'launched',
                DevelopmentDossier.launched_on.is_not(None)).limit(2)))
            if len(dossiers) == 1:
                record_launch(db, user, plan, dossiers[0], day_zero=date.fromisoformat(dossiers[0].launched_on))
                for days in (30, 60, 90):
                    resolve_task(db, tenant, f'development_review_{days}', dossiers[0].id)
