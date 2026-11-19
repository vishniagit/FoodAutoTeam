"""Meeting lifecycle, appointed membership, ballots and signed protocols."""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select

from ..committee_models import (
    CommitteeCase, CommitteeCondition, CommitteeDecision, CommitteeItem, CommitteeMeeting,
    CommitteeMember, CommitteeProtocol, CommitteeScore, CommitteeSnapshot, CommitteeVote,
)
from ..committee_schemas import Policy
from ..models import Notification, now
from ..security import permissions
from ..workspace_models import Idea
from . import committee_admission as admission, committee_material as material
from .approval_gates import consume_gate
from .audit import log
from .committee_common import (
    denied, get, invalid, need, policy_at, rows, seat_assignments, staff, stale,
    timezone, version, weekly_slot,
)
from .operations import claim, emit, resolve_task
from .sla import utc
from .sku_launch import digest

NOTICE_KINDS = ('committee.scheduled', 'committee.vote_requested', 'committee.decided', 'committee.cancelled', 'committee.reminder')


def meeting_rows(db, meeting, model):
    return list(db.scalars(rows(model, meeting.tenant_id).where(model.meeting_id == meeting.id)
                           .order_by(model.position if model is CommitteeItem else model.created_at, model.id)))


def assigned(db, user, meeting):
    return db.scalar(rows(CommitteeMember, meeting.tenant_id).where(
        CommitteeMember.meeting_id == meeting.id, CommitteeMember.subject == user['id']))


def configured(db, tenant):
    policy = policy_at(db, tenant)
    if policy is None:
        invalid('Сохраните состав и настройки комитета')
    return policy, Policy.model_validate(policy.settings)


def can_create(db, user):
    grants = permissions(user)
    latest = policy_at(db, user['tenant_id'])
    if latest is None or 'committee.finalize' not in grants:
        return False
    chair = next((seat['employee_id'] for seat in latest.settings['members'] if seat['chair']), None)
    employee = staff(db, user['tenant_id']).get(chair)
    return bool(employee and employee.subject == user['id'])


def coordination(user):
    return bool(permissions(user) & {'committee.manage', 'committee.filter'})


def can_manage(db, user, meeting):
    if meeting.state == 'draft':
        if coordination(user):
            return True
        latest = policy_at(db, meeting.tenant_id)
        if latest:
            secretary = staff(db, meeting.tenant_id).get(latest.settings.get('secretary_id'))
            return bool(secretary and secretary.subject == user['id'])
        return False
    return user['id'] in (meeting.chair_subject, meeting.secretary_subject) or 'committee.manage' in permissions(user)


def can_finalize(user, meeting):
    return user['id'] == meeting.chair_subject and 'committee.finalize' in permissions(user)


def access(db, user, meeting):
    need(user, 'committee.read')
    if can_manage(db, user, meeting):
        return
    if meeting.state != 'draft' and assigned(db, user, meeting):
        return
    raise HTTPException(404, 'Заседание не найдено')


def audit(db, user, event, meeting, **details):
    log(db, user, 'committee.' + event, {'meeting_id': meeting.id, 'version': meeting.version, **details})


def schedule_row(db, user, starts_at, zone, extraordinary):
    row = CommitteeMeeting(tenant_id=user['tenant_id'], starts_at=starts_at,
        ends_at=starts_at + timedelta(hours=1), extraordinary=extraordinary, timezone=zone)
    db.add(row)
    db.flush()
    audit(db, user, 'meeting_draft_created', row, starts_at=starts_at.isoformat(), extraordinary=extraordinary)
    return row


def ensure_weekly_draft(db, user):
    tenant = user['tenant_id']
    saved = policy_at(db, tenant)
    current = db.scalar(rows(CommitteeMeeting, tenant).where(
        CommitteeMeeting.state == 'draft', CommitteeMeeting.extraordinary.is_(False)))
    if saved is None or not next(admission.current_queue(db, tenant), None):
        return current
    policy = Policy.model_validate(saved.settings)
    zone = timezone(db, tenant)
    slot = weekly_slot(policy, zone)
    while db.scalar(rows(CommitteeMeeting, tenant).where(
            CommitteeMeeting.extraordinary.is_(False), CommitteeMeeting.state.in_(('scheduled', 'open', 'closed')),
            CommitteeMeeting.starts_at == slot).limit(1)):
        slot = weekly_slot(policy, zone, slot)
    if current is None:
        return schedule_row(db, user, slot, zone, False)
    if utc(current.starts_at) != slot and current.selected_case_ids is None:
        current.starts_at, current.ends_at, current.timezone = slot, slot + timedelta(hours=1), zone
        current.version += 1
        audit(db, user, 'weekly_draft_updated', current, starts_at=slot.isoformat())
    return current


def create(db, user, body):
    if body.expected_version != 0:
        stale()
    if not can_create(db, user):
        denied('Внеочередное заседание назначает председатель')
    if body.starts_at <= now():
        invalid('Укажите будущее время заседания')
    return schedule_row(db, user, utc(body.starts_at), timezone(db, user['tenant_id']), True).id


def draft_queue(db, meeting):
    selection = meeting.selected_case_ids
    return [(case, idea) for case, idea in admission.current_queue(db, meeting.tenant_id)
            if selection is None or case.id in selection][:100]


def edit_agenda(db, user, identity, body):
    meeting = get(db, CommitteeMeeting, user['tenant_id'], identity)
    access(db, user, meeting)
    if not can_manage(db, user, meeting):
        denied()
    version(meeting, body)
    if meeting.state != 'draft':
        invalid('Выбирать пункты можно для черновика')
    available = {case.id for case, _ in admission.current_queue(db, meeting.tenant_id)}
    if not set(body.case_ids) <= available or len(set(body.case_ids)) != len(body.case_ids):
        invalid('Укажите актуальные пункты очереди без повторов')
    meeting.selected_case_ids = body.case_ids or None
    meeting.version += 1
    audit(db, user, 'agenda_updated', meeting, case_ids=body.case_ids)
    return meeting.id


def save_members(db, meeting, policy, employees):
    assignments = seat_assignments(policy, employees, meeting.replacements)
    for old in meeting_rows(db, meeting, CommitteeMember):
        db.delete(old)
    db.flush()
    for seat, employee, substituted in assignments:
        member = CommitteeMember(tenant_id=meeting.tenant_id, meeting_id=meeting.id, seat_id=seat.employee_id,
            employee_id=employee.id, subject=employee.subject, name=employee.name, roles=employee.roles,
            voting=seat.voting, chair=seat.chair, substitute=substituted)
        db.add(member)
        if seat.chair:
            meeting.chair_subject = member.subject
        if seat.employee_id == policy.secretary_id:
            meeting.secretary_subject = member.subject
    db.flush()


def notify(db, meeting, kind, title, *, voters_only=False, exclude=()):
    for member in meeting_rows(db, meeting, CommitteeMember):
        if member.subject in exclude or (voters_only and not member.voting):
            continue
        role = 'committee:' + digest(member.subject)[:32]
        condition = (Notification.kind == kind, Notification.object_ref == meeting.id, Notification.role == role)
        existing = db.scalar(rows(Notification, meeting.tenant_id).where(*condition))
        if existing:
            existing.title, existing.last_event_at, existing.resolved_at = title, now(), None
            existing.event_count += 1
        else:
            db.add(Notification(tenant_id=meeting.tenant_id, kind=kind, object_ref=meeting.id,
                                role=role, subject=member.subject, title=title))


def resolve_notices(db, meeting, kind=None):
    query = rows(Notification, meeting.tenant_id).where(Notification.object_ref == meeting.id,
        Notification.kind.in_(NOTICE_KINDS), Notification.resolved_at.is_(None))
    if kind:
        query = query.where(Notification.kind == kind)
    for notice in db.scalars(query):
        notice.resolved_at = now()


def item_sources(db, item, lock=False):
    tenant = item.tenant_id
    case = get(db, CommitteeCase, tenant, item.case_id)
    idea = get(db, Idea, tenant, case.idea_id, lock=lock)
    if lock:
        case = get(db, CommitteeCase, tenant, case.id, lock=True)
    return case, idea, get(db, CommitteeSnapshot, tenant, item.snapshot_id)


def is_current(db, case, idea, snapshot):
    return case.state in ('scheduled', 'eligible') and material.research_unchanged(db, idea, snapshot)


def move_item(db, user, meeting, item, action, reason):
    case, idea, snapshot = item_sources(db, item, lock=True)
    item.state, item.reason = action, reason
    item.version += 1
    if case.state == 'scheduled' and case.idea_version == idea.version:
        if action != 'withdrawn' and material.research_unchanged(db, idea, snapshot):
            case.state = 'eligible'
        else:
            case.state, case.snapshot_id, case.admitted_at = 'rework', None, None
            case.filter_result, case.reason = None, reason
            rework_due(db, case, idea)
        case.version += 1
    audit(db, user, 'item_' + action, meeting, item_id=item.id, item_version=item.version, reason=reason)


def rework_due(db, case, idea):
    case.due_at = None
    admission.rework_task(db, case, idea.title)


def publish(db, user, meeting):
    revision, policy = configured(db, meeting.tenant_id)
    if utc(meeting.starts_at) <= now():
        invalid('Перенесите заседание на будущее время')
    meeting.secretary_subject = None
    save_members(db, meeting, policy, staff(db, meeting.tenant_id))
    candidates = draft_queue(db, meeting)
    if not candidates:
        invalid('В очереди нет актуальных допущенных идей')
    position = 0
    for case, idea in candidates:
        idea = get(db, Idea, meeting.tenant_id, idea.id, lock=True)
        case = get(db, CommitteeCase, meeting.tenant_id, case.id, lock=True)
        if not case.snapshot_id:
            continue
        snapshot = get(db, CommitteeSnapshot, meeting.tenant_id, case.snapshot_id)
        if not is_current(db, case, idea, snapshot):
            continue
        position += 1
        last_round = db.scalar(select(func.max(CommitteeItem.round_no)).where(
            CommitteeItem.tenant_id == meeting.tenant_id, CommitteeItem.case_id == case.id)) or 0
        db.add(CommitteeItem(tenant_id=meeting.tenant_id, meeting_id=meeting.id, case_id=case.id,
                             snapshot_id=material.bind_shortlist(db, user, snapshot, idea, revision.version).id, position=position, round_no=last_round + 1))
        case.state, case.version = 'scheduled', case.version + 1
    if position == 0:
        invalid('В очереди нет актуальных допущенных идей')
    meeting.state = 'scheduled'
    meeting.policy_version, meeting.policy_snapshot = revision.version, revision.settings
    notify(db, meeting, 'committee.scheduled', 'Назначено заседание ассортиментного комитета')
    ensure_weekly_draft(db, user)


def open_meeting(db, user, meeting):
    revision, policy = configured(db, meeting.tenant_id)
    meeting.secretary_subject = None
    save_members(db, meeting, policy, staff(db, meeting.tenant_id))
    if not can_finalize(user, meeting) and meeting.secretary_subject != user['id'] and 'committee.manage' not in permissions(user):
        denied()
    meeting.policy_version, meeting.policy_snapshot = revision.version, revision.settings
    meeting.state = 'open'
    for item in meeting_rows(db, meeting, CommitteeItem):
        case, idea, snapshot = item_sources(db, item, lock=True)
        if item.state != 'scheduled':
            continue
        if is_current(db, case, idea, snapshot):
            item.snapshot_id, item.state = material.freeze(db, snapshot, revision.version).id, 'open'
            item.version += 1
        else:
            move_item(db, user, meeting, item, 'postponed', 'Материалы устарели до открытия голосования')
    resolve_notices(db, meeting, 'committee.scheduled')
    resolve_notices(db, meeting, 'committee.reminder')
    if any(item.state == 'open' for item in meeting_rows(db, meeting, CommitteeItem)):
        notify(db, meeting, 'committee.vote_requested', 'Комитет ждёт ваш голос', voters_only=True)


def save_protocol(db, user, meeting, amendment=''):
    latest = latest_protocol(db, meeting)
    items = meeting_rows(db, meeting, CommitteeItem)
    if latest:
        content = latest.content
    else:
        content = {'policy_version': meeting.policy_version, 'policy': meeting.policy_snapshot,
            'items': [{'id': item.id, 'snapshot_id': item.snapshot_id, 'state': item.state, 'reason': item.reason,
                       'decision_id': decision.id if (decision := decision_for(db, item)) else None,
                       'vote_ids': [vote.id for vote in vote_history(db, item)]} for item in items]}
    revision = latest.revision + 1 if latest else 1
    row = CommitteeProtocol(tenant_id=meeting.tenant_id, meeting_id=meeting.id, revision=revision,
        previous_id=latest.id if latest else None, author=user['id'], amendment=amendment,
        content_hash=digest([meeting.id, revision, user['id'], amendment, content]), content=content)
    db.add(row)
    db.flush()
    audit(db, user, 'protocol_signed', meeting, protocol_id=row.id, revision=revision, content_hash=row.content_hash)


def meeting_action(db, user, identity, body):
    meeting = get(db, CommitteeMeeting, user['tenant_id'], identity)
    access(db, user, meeting)
    if not can_manage(db, user, meeting):
        denied()
    version(meeting, body)
    action = body.action
    permitted = {
        'publish': {'draft'}, 'open': {'scheduled'}, 'close': {'open'},
        'reschedule': {'draft', 'scheduled'}, 'cancel': {'draft', 'scheduled', 'open'},
        'replace': {'draft', 'scheduled'}, 'amend_protocol': {'closed'},
    }
    if meeting.state not in permitted[action]:
        invalid('Действие недоступно в этом состоянии заседания')
    if action in ('close', 'amend_protocol') and not can_finalize(user, meeting):
        denied('Протокол подписывает назначенный председатель')
    meeting.version += 1
    if action == 'publish':
        publish(db, user, meeting)
    elif action == 'open':
        open_meeting(db, user, meeting)
    elif action == 'replace':
        _, policy = configured(db, meeting.tenant_id)
        meeting.replacements = body.replacements
        assignments = staff(db, meeting.tenant_id)
        seat_assignments(policy, assignments, body.replacements)
        if meeting.state == 'scheduled':
            resolve_notices(db, meeting)
            meeting.secretary_subject = None
            save_members(db, meeting, policy, assignments)
            notify(db, meeting, 'committee.scheduled', 'Обновлён состав заседания комитета')
    elif action == 'reschedule':
        if not body.starts_at or body.starts_at <= now() or not body.reason:
            invalid('Укажите новое будущее время и причину переноса')
        meeting.starts_at = utc(body.starts_at)
        meeting.ends_at = meeting.starts_at + timedelta(hours=1)
        if meeting.state == 'scheduled':
            resolve_notices(db, meeting, 'committee.reminder')
            notify(db, meeting, 'committee.scheduled', 'Заседание комитета перенесено')
    elif action == 'cancel':
        if not body.reason:
            invalid('Укажите причину отмены')
        if any(item.state == 'decided' for item in meeting_rows(db, meeting, CommitteeItem)):
            invalid('В заседании есть решения. Закройте его с протоколом')
        for item in meeting_rows(db, meeting, CommitteeItem):
            if item.state in ('scheduled', 'open'):
                move_item(db, user, meeting, item, 'postponed', body.reason)
        meeting.state = 'cancelled'
        resolve_notices(db, meeting)
        notify(db, meeting, 'committee.cancelled', 'Заседание комитета отменено')
        ensure_weekly_draft(db, user)
    elif action == 'close':
        for item in meeting_rows(db, meeting, CommitteeItem):
            if item.state == 'open':
                case, idea, snapshot = item_sources(db, item, lock=True)
                if not is_current(db, case, idea, snapshot) or not calculate_quorum(db, meeting, item)['met']:
                    reason = ('Материалы устарели' if not is_current(db, case, idea, snapshot) else 'Кворум не набран')
                    move_item(db, user, meeting, item, 'postponed', reason)
                else:
                    invalid('Завершите голосование по каждому пункту с кворумом')
        meeting.state = 'closed'
        resolve_notices(db, meeting, 'committee.vote_requested')
        save_protocol(db, user, meeting)
        ensure_weekly_draft(db, user)
    else:
        if not body.reason:
            invalid('Укажите причину исправления протокола')
        save_protocol(db, user, meeting, body.reason)
    audit(db, user, 'meeting_' + action, meeting, state=meeting.state, reason=body.reason,
          policy_version=meeting.policy_version, replacements=meeting.replacements)
    if action in ('publish', 'open', 'reschedule', 'cancel', 'close', 'replace'):
        emit(db, meeting.tenant_id, 'committee.calendar_changed', {
            'meeting_id': meeting.id, 'version': meeting.version, 'status': meeting.state,
            'starts_at': utc(meeting.starts_at).isoformat(), 'ends_at': utc(meeting.ends_at).isoformat(),
            'timezone': meeting.timezone})
    return meeting.id


def item_access(db, user, identity):
    item = get(db, CommitteeItem, user['tenant_id'], identity)
    meeting = get(db, CommitteeMeeting, user['tenant_id'], item.meeting_id)
    access(db, user, meeting)
    return item, meeting


def item_action(db, user, identity, body):
    item, meeting = item_access(db, user, identity)
    if not can_manage(db, user, meeting):
        denied()
    version(item, body)
    if item.state not in ('scheduled', 'open'):
        invalid('Этот раунд уже завершён')
    move_item(db, user, meeting, item, 'postponed' if body.action == 'postpone' else 'withdrawn', body.reason)
    ensure_weekly_draft(db, user)
    return item.id


def open_item(db, user, identity, body):
    item, meeting = item_access(db, user, identity)
    version(item, body)
    if item.state != 'open' or meeting.state != 'open':
        invalid('Голосование по этому пункту закрыто')
    case, idea, snapshot = item_sources(db, item, lock=True)
    if not is_current(db, case, idea, snapshot):
        stale('Материалы устарели. Перенесите пункт на повторную проверку')
    return item, meeting


def score_rows(db, item):
    ordered = db.scalars(rows(CommitteeScore, item.tenant_id).where(CommitteeScore.item_id == item.id)
                         .order_by(CommitteeScore.revision.desc()))
    latest = {}
    for record in ordered:
        latest.setdefault(record.criterion, record)
    return latest


def score_card(db, meeting, item):
    scores = {key: row.evidence for key, row in score_rows(db, item).items()}
    if meeting.policy_snapshot is None:
        return scores, None, None
    weights = meeting.policy_snapshot['weights']
    if any(key not in scores or scores[key]['score'] is None for key in weights):
        return scores, None, None
    score = sum(weight * scores[key]['score'] for key, weight in weights.items()) / 5
    policy = meeting.policy_snapshot
    recommendation = 'introduce' if score >= policy['introduce_at'] else 'rework' if score >= policy['rework_at'] else 'reject'
    return scores, score, recommendation


def score(db, user, identity, body):
    item, meeting = open_item(db, user, identity, body)
    if not assigned(db, user, meeting):
        denied()
    grants = permissions(user)
    if 'margin' in body.scores and 'finance.read' not in grants:
        denied('Оценка маржи требует доступа к финансам')
    existing = score_rows(db, item)
    for key, evidence in body.scores.items():
        db.add(CommitteeScore(tenant_id=item.tenant_id, item_id=item.id, snapshot_id=item.snapshot_id, criterion=key,
            revision=existing[key].revision + 1 if key in existing else 1, author=user['id'],
            evidence=evidence.model_dump(mode='json')))
    item.version += 1
    audit(db, user, 'scores_recorded', meeting, item_id=item.id, item_version=item.version, criteria=list(body.scores))
    return item.id


def vote_history(db, item):
    return list(db.scalars(rows(CommitteeVote, item.tenant_id).where(CommitteeVote.item_id == item.id)
                           .order_by(CommitteeVote.revision.desc(), CommitteeVote.created_at, CommitteeVote.id)))


def latest_votes(db, item):
    latest = {}
    for row in vote_history(db, item):
        latest.setdefault(row.member_id, row)
    return latest


def vote(db, user, identity, body):
    need(user, 'committee.vote')
    item, meeting = open_item(db, user, identity, body)
    member = assigned(db, user, meeting)
    if member is None or not member.voting:
        denied('Голосовать могут назначенные голосующие участники')
    case, _, snapshot = item_sources(db, item)
    if case.owner_id == user['id'] and snapshot.content['market_review']['conflict_disclosure'] and body.choice != 'recuse':
        invalid('Автор с заявленным конфликтом интересов может оформить только самоотвод')
    if body.include_opinion and not body.special_opinion:
        invalid('Добавьте текст особого мнения')
    latest = latest_votes(db, item).get(member.id)
    row = CommitteeVote(tenant_id=item.tenant_id, item_id=item.id, member_id=member.id,
        revision=latest.revision + 1 if latest else 1, **body.model_dump(exclude={'expected_version', 'request_key'}))
    db.add(row)
    item.version += 1
    audit(db, user, 'vote_recorded', meeting, item_id=item.id, item_version=item.version, revision=row.revision)
    return item.id


def calculate_quorum(db, meeting, item):
    policy = meeting.policy_snapshot
    members = {member.id: member for member in meeting_rows(db, meeting, CommitteeMember)}
    counts = dict(introduce=0, rework=0, reject=0)
    roles = set()
    for member_id, ballot in latest_votes(db, item).items():
        member = members.get(member_id)
        if member and member.voting and ballot.choice in counts:
            counts[ballot.choice] += 1
            roles.update(member.roles)
    counted = sum(counts.values())
    head, finance = 'head' in roles, 'finance' in roles
    return {'counted': counted, 'minimum': policy['quorum'], 'counts': counts,
        'head_present': head, 'finance_present': finance,
        'met': counted >= policy['quorum'] and (head or not policy['require_head']) and (finance or not policy['require_finance'])}


def decision_for(db, item):
    return db.scalar(rows(CommitteeDecision, item.tenant_id).where(CommitteeDecision.item_id == item.id))


def latest_protocol(db, meeting, revision=None):
    query = rows(CommitteeProtocol, meeting.tenant_id).where(CommitteeProtocol.meeting_id == meeting.id)
    if revision is not None:
        query = query.where(CommitteeProtocol.revision == revision)
    return db.scalar(query.order_by(CommitteeProtocol.revision.desc()).limit(1))


def finalize(db, user, identity, body):
    item, meeting = open_item(db, user, identity, body)
    if not can_finalize(user, meeting):
        denied('Решение подписывает назначенный председатель')
    case, idea, snapshot = item_sources(db, item, lock=True)
    quorum = calculate_quorum(db, meeting, item)
    if not quorum['met']:
        reason = 'Кворум не набран. Пункт перенесён'
        move_item(db, user, meeting, item, 'postponed', reason)
        ensure_weekly_draft(db, user)
        return item.id

    _, total, recommendation = score_card(db, meeting, item)
    outcome = next((choice for choice, count in quorum['counts'].items() if count * 2 > quorum['counted']), None)
    auto_reason, approval_id = None, None
    if not outcome:
        outcome, auto_reason = 'rework', 'Ни один вариант не получил строгого большинства'
    order = {'reject': 0, 'rework': 1, 'introduce': 2}
    if body.outcome and body.outcome != outcome:
        if order[body.outcome] >= order[outcome] or not body.reason:
            invalid('Изменить исход можно только в более строгую сторону с объяснением')
        outcome = body.outcome
    if outcome != recommendation and not body.reason and not auto_reason:
        invalid('Объясните расхождение с рекомендацией или отсутствие полной оценки')
    if outcome in ('rework', 'reject') and not (body.reason or auto_reason):
        invalid('Укажите причину решения')
    if body.conditions and outcome != 'introduce':
        invalid('Условия запуска добавляются к решению «Вводим»')
    if outcome == 'introduce':
        if total is None or recommendation != 'introduce':
            invalid('Для решения «Вводим» заполните скоринговую карту и достигните порога политики')
        finance = snapshot.content['finance_review']
        if not finance['confirmed'] or snapshot.content['market_review']['critical_blocker'] or case.filter_result != 'pass':
            invalid('Условия допуска для решения «Вводим» не выполнены')
        employees = staff(db, meeting.tenant_id)
        participating = {member.employee_id for member in meeting_rows(db, meeting, CommitteeMember)}
        for condition in body.conditions:
            if condition.supplier_rule and condition.supplier_rule.supplier_id:
                from ..workspace_models import Supplier
                supplier = get(db, Supplier, meeting.tenant_id, condition.supplier_rule.supplier_id)
                if supplier.status in ('blocked', 'rejected'):
                    invalid('Комитет не может закрепить заблокированного поставщика')
            if condition.assignee_id not in employees or condition.verifier_id not in employees:
                invalid('Назначьте действующих сотрудников организации для каждого условия')
            if condition.assignee_id not in participating or condition.verifier_id not in participating:
                invalid('Назначьте исполнителя и проверяющего из состава заседания')
            if condition.assignee_id == condition.verifier_id:
                invalid('Исполнитель и проверяющий должны быть разными сотрудниками')
            if condition.due_on < now().date():
                invalid('Срок условия должен быть сегодня или позже')
        execution = consume_gate(db, user, 'idea', idea, 'approve')
        approval_id = execution.id if execution else None
    old_version = idea.version
    claim(db, idea, old_version)
    case.idea_version = idea.version
    case.reason = body.reason or auto_reason or ''
    idea.reason = case.reason
    if outcome == 'introduce':
        idea.status, case.state = 'approved', 'approved'
    elif outcome == 'reject':
        idea.status, case.state = 'rejected', 'rejected'
    else:
        idea.status, case.state = 'draft', 'rework'
        case.triage_by, case.triage_at = None, None
        case.reviews, case.snapshot_id, case.research_ref = {}, None, None
        case.filter_result, case.admitted_at = None, None
        rework_due(db, case, idea)
    case.version += 1
    item.state, item.version = 'decided', item.version + 1
    previous = db.scalar(rows(CommitteeDecision, item.tenant_id).where(CommitteeDecision.case_id == case.id)
                         .order_by(CommitteeDecision.created_at.desc()).limit(1))
    result = {'quorum': quorum, 'score': total, 'recommendation': recommendation,
              'system_reason': auto_reason, 'policy_version': meeting.policy_version}
    decision = CommitteeDecision(tenant_id=item.tenant_id, item_id=item.id, case_id=case.id, snapshot_id=snapshot.id,
        outcome=outcome, reason=body.reason, author=user['id'], idea_version_before=old_version,
        idea_version_after=idea.version, approval_execution_id=approval_id, result=result,
        supersedes_id=previous.id if previous else None)
    db.add(decision)
    db.flush()
    for condition in body.conditions:
        db.add(CommitteeCondition(tenant_id=item.tenant_id, decision_id=decision.id,
                                  requirement=condition.model_dump(mode='json', exclude_none=True)))
    if outcome == 'introduce':
        from .committee_launch import create_plan
        create_plan(db, user, idea, decision, meeting, snapshot)
    if outcome != 'rework':
        resolve_task(db, case.tenant_id, 'committee_rework', case.idea_id)
    audit(db, user, 'item_finalized', meeting, item_id=item.id, item_version=item.version, decision_id=decision.id,
          case_id=case.id, idea_version_before=old_version, idea_version_after=idea.version, outcome=outcome,
          snapshot_id=snapshot.id, approval_execution_id=approval_id, quorum=quorum)
    notify(db, meeting, 'committee.decided', 'Комитет принял решение по пункту повестки')
    if not any(other.state == 'open' for other in meeting_rows(db, meeting, CommitteeItem)):
        resolve_notices(db, meeting, 'committee.vote_requested')
    return item.id


def verify_condition(db, user, identity, body):
    tenant = user['tenant_id']
    condition = get(db, CommitteeCondition, tenant, identity)
    decision = get(db, CommitteeDecision, tenant, condition.decision_id)
    item, meeting = item_access(db, user, decision.item_id)
    employee = staff(db, tenant).get(condition.requirement['verifier_id'])
    if not employee or employee.subject != user['id']:
        denied('Условие подтверждает назначенный проверяющий')
    version(condition, body)
    from .committee_launch import local_today
    today = local_today(db, tenant)
    valid_until = (condition.evidence or {}).get('valid_until')
    if condition.status == 'verified' and (not valid_until or valid_until >= today.isoformat()):
        invalid('Условие уже подтверждено')
    rule = condition.requirement.get('supplier_rule') or {}
    if rule.get('kind') == 'valid_document' and not body.valid_until:
        invalid('Укажите срок действия документа')
    if body.valid_until and body.valid_until < today:
        invalid('Срок действия основания уже прошёл')
    condition.status, condition.version = 'verified', condition.version + 1
    condition.evidence = {'note': body.evidence, 'author': user['id'], 'at': now().isoformat(),
                          'valid_until': str(body.valid_until) if body.valid_until else None}
    audit(db, user, 'condition_verified', meeting, item_id=item.id, condition_id=condition.id,
          condition_version=condition.version, decision_id=decision.id, evidence=condition.evidence)
    return item.id
