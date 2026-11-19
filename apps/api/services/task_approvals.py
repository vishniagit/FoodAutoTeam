"""Task approval commands: task ACL, task lock, CAS and audit in one transaction."""
from ..security import effective_roles
from hashlib import sha256
import json
from uuid import NAMESPACE_URL, uuid5
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from ..models import Audit, Notification, TaskApproval as Step, TaskApprovalTemplate as Template, now
from ..security import ROLES, permissions
from ..workspace_models import Employee
from . import platform_tasks as tasks, task_transitions
from .audit import log
from .operations import claim
from .sla import utc
from .task_visibility import COMMITTEE_LAUNCH_SOURCE_PREFIX


def administer(user):
    grants = permissions(user)
    if 'tasks.admin' not in grants and not ('admin' in effective_roles(user) and 'tasks.write' in grants):
        raise HTTPException(403, 'Шаблоны цепочек настраивает администратор задач')


def template_view(row):
    return {k: getattr(row, k) for k in ('id', 'name', 'steps', 'active', 'version')}


def templates(db, user):
    administer(user)
    return [template_view(t) for t in db.scalars(select(Template).where(
        Template.tenant_id == user['tenant_id']).order_by(Template.name, Template.id))]


def validate_steps(db, user, steps, task=None):
    for step in steps:
        role = step.get('approver_role')
        if role:
            if role not in ROLES or role == 'viewer': raise HTTPException(422, 'Неизвестная роль согласующего')
            if task and role not in (task.role, 'head', 'admin'):
                raise HTTPException(422, 'Роль согласующего не видит эту задачу')
        else:
            person = db.scalar(select(Employee).where(Employee.tenant_id == user['tenant_id'],
                Employee.subject == step['approver_user_id'], Employee.active.is_(True)))
            if not person or not set(person.roles) - {'viewer'}:
                raise HTTPException(422, 'Согласующий не найден или неактивен')
            if task and not set(person.roles) & {task.role, 'head', 'admin'}:
                raise HTTPException(422, 'Согласующий не видит эту задачу')


def save_template(db, user, body):
    administer(user)
    steps = [s.model_dump() for s in body.steps]
    validate_steps(db, user, steps)
    if hasattr(body, 'id'):
        row = db.scalar(select(Template).where(Template.tenant_id == user['tenant_id'],
            Template.id == body.id).with_for_update())
        if row is None: raise HTTPException(404, 'Шаблон не найден')
        claim(db, row, body.expected_version)
    else:
        row = Template(tenant_id=user['tenant_id']); db.add(row)
    row.name, row.steps, row.active = body.name, steps, body.active
    db.flush()
    log(db, user, 'task.approval_template_saved', {'id': row.id, **template_view(row)})
    return template_view(row)


def author(db, task):
    return db.scalar(select(Audit.actor).where(Audit.tenant_id == task.tenant_id,
        Audit.action == 'task.created', Audit.detail['id'].as_string() == task.id).order_by(Audit.created_at, Audit.id).limit(1))


def may_start(db, user, task):
    if task.source.startswith(COMMITTEE_LAUNCH_SOURCE_PREFIX):
        return False
    own = db.scalar(select(Employee.id).where(Employee.tenant_id == task.tenant_id,
        Employee.id == task.assignee_id, Employee.subject == user['id'], Employee.active.is_(True))) if task.assignee_id else None
    return 'tasks.write' in permissions(user) or bool(own) or author(db, task) == user['id']


def is_approver(user, step):
    return (step.approver_user_id == user['id'] if step.approver_user_id else step.approver_role in effective_roles(user))


def rows(db, task):
    return list(db.scalars(select(Step).where(Step.tenant_id == task.tenant_id, Step.task_id == task.id)
        .order_by(Step.round_no, Step.step_order)))


def present(db, user, task, steps=None):
    steps = rows(db, task) if steps is None else steps
    names = dict(db.execute(select(Employee.subject, Employee.name).where(Employee.tenant_id == task.tenant_id)).all()) if steps else {}
    latest = max((s.round_no for s in steps), default=0)
    current = [s for s in steps if s.round_no == latest]
    active = task.approval_state == 'in_review'
    return {
        'approval_state': task.approval_state,
        'approval_current': next((s.step_order for s in current if s.status == 'pending'), len(current)),
        'approval_total': len(current),
        'can_start_approval': not active and task.status not in ('done', 'cancelled') and may_start(db, user, task),
        'approvals': [{**{k: getattr(s, k) for k in ('id', 'round_no', 'step_order', 'approver_user_id', 'approver_role',
            'label', 'status', 'requested_by', 'decided_by', 'decided_at', 'comment', 'version')},
            'decided_at': utc(s.decided_at) if s.decided_at else None,
            'approver_name': names.get(s.approver_user_id, s.approver_user_id) if s.approver_user_id else ROLES.get(s.approver_role, s.approver_role),
            'can_decide': active and s.status == 'pending' and is_approver(user, s) and 'tasks.write' in permissions(user),
            'can_skip': active and s.status == 'pending' and 'admin' in effective_roles(user) and 'tasks.write' in permissions(user)} for s in steps],
        'approval_templates': [template_view(t) for t in db.scalars(select(Template).where(
            Template.tenant_id == task.tenant_id, Template.active.is_(True)).order_by(Template.name, Template.id))],
    }


def replay(db, user, task, body, command):
    fingerprint = sha256(json.dumps({'command': command, 'body': body.model_dump(mode='json')}, sort_keys=True).encode()).hexdigest()
    key = str(uuid5(NAMESPACE_URL, json.dumps([task.tenant_id, task.id, user['id'], str(body.request_key)])))
    previous = db.get(Audit, key)
    if previous:
        if previous.action != 'task.approval_command' or previous.detail.get('fingerprint') != fingerprint:
            raise HTTPException(409, 'Ключ запроса уже использован для другой команды')
        return True, key, fingerprint
    return False, key, fingerprint


def receipt(db, user, task, key, fingerprint):
    db.add(Audit(id=key, tenant_id=task.tenant_id, actor=user['id'], action='task.approval_command',
        detail={'id': task.id, 'fingerprint': fingerprint}))


def notify(db, task, kind, role, subject, title):
    row = db.scalar(select(Notification).where(Notification.tenant_id == task.tenant_id,
        Notification.object_ref == task.id, Notification.kind == kind, Notification.role == role))
    if row:
        row.subject, row.title = subject, title[:250]
        row.event_count += 1
        row.last_event_at, row.resolved_at = now(), None
    else:
        db.add(Notification(tenant_id=task.tenant_id, kind=kind, object_ref=task.id,
            role=role, subject=subject, title=title[:250]))


def waiting_notice(db, task, step):
    notify(db, task, 'task.approval_waiting', step.approver_role or task.role,
        step.approver_user_id, f'Ждёт вашего согласования: {task.title}')


def start(db, user, identity, body):
    task = tasks.get(db, user, identity, True)
    if not may_start(db, user, task): raise HTTPException(403, 'Нельзя отправить эту задачу на согласование')
    repeated, key, fingerprint = replay(db, user, task, body, 'start')
    if repeated: return tasks.detail(db, user, task)
    if task.version != body.expected_version: raise HTTPException(409, 'Задача изменилась. Обновите страницу')
    if task.status in ('done', 'cancelled') or task.approval_state == 'in_review':
        raise HTTPException(422, 'Задача закрыта или уже на согласовании')
    if body.template_id:
        template = db.scalar(select(Template).where(Template.tenant_id == task.tenant_id,
            Template.id == body.template_id, Template.active.is_(True)))
        if template is None: raise HTTPException(404, 'Активный шаблон не найден')
        steps = template.steps
    else: steps = [s.model_dump() for s in body.steps]
    validate_steps(db, user, steps, task)
    round_no = (db.scalar(select(func.max(Step.round_no)).where(Step.tenant_id == task.tenant_id, Step.task_id == task.id)) or 0)+1
    if task.status != 'waiting':
        task_transitions.change_status(db, task, task.version, 'waiting', mode='manual', source_kind='task.approval_started', actor=user['id'])
    else: claim(db, task, task.version)
    task.approval_state = 'in_review'
    chain = [Step(tenant_id=task.tenant_id, task_id=task.id, round_no=round_no, step_order=s['order'],
        approver_user_id=s.get('approver_user_id'), approver_role=s.get('approver_role'), label=s['label'],
        status='pending' if i == 0 else 'waiting', requested_by=user['id'], requested_role=user['roles'][0]) for i, s in enumerate(steps)]
    db.add_all(chain); db.flush()
    waiting_notice(db, task, chain[0])
    log(db, user, 'task.approval_started', {'id': task.id, 'round_no': round_no, 'steps': [s.id for s in chain]})
    receipt(db, user, task, key, fingerprint)
    return tasks.detail(db, user, task)


def decide(db, user, identity, step_id, body):
    task = tasks.get(db, user, identity, True)
    step = db.scalar(select(Step).where(Step.tenant_id == task.tenant_id, Step.task_id == task.id, Step.id == step_id))
    if step is None: raise HTTPException(404, 'Шаг не найден')
    if body.decision == 'skipped':
        if 'admin' not in effective_roles(user): raise HTTPException(403, 'Пропустить шаг может только администратор')
    elif not is_approver(user, step): raise HTTPException(403, 'Решение принимает текущий согласующий')
    repeated, key, fingerprint = replay(db, user, task, body, 'decision:'+step.id)
    if repeated: return tasks.detail(db, user, task)
    if step.version != body.expected_version: raise HTTPException(409, 'Шаг уже изменился. Обновите страницу')
    if step.status != 'pending' or task.approval_state != 'in_review': raise HTTPException(409, 'Шаг сейчас не ожидает решения')
    # Task CAS serializes both decisions and concurrent edits, even without row locks on SQLite.
    claim(db, task, task.version)
    claim(db, step, body.expected_version)
    step.status, step.decided_by, step.decided_at, step.comment = body.decision, user['id'], now(), body.comment or None
    chain = list(db.scalars(select(Step).where(Step.tenant_id == task.tenant_id, Step.task_id == task.id,
        Step.round_no == step.round_no).order_by(Step.step_order)))
    for notice in db.scalars(select(Notification).where(Notification.tenant_id == task.tenant_id,
            Notification.object_ref == task.id, Notification.kind == 'task.approval_waiting', Notification.resolved_at.is_(None))):
        notice.resolved_at = now()
    if body.decision == 'rejected':
        task.approval_state = 'rejected'
        for remaining in chain:
            if remaining.status == 'waiting':
                remaining.status, remaining.version = 'skipped', remaining.version+1
        # Assignment stays with the executor; the author receives the decision.
    else:
        following = next((s for s in chain if s.status == 'waiting'), None)
        if following:
            following.status, following.version = 'pending', following.version+1
            waiting_notice(db, task, following)
        else: task.approval_state = 'approved'
    if task.approval_state != 'in_review':
        task_transitions.change_status(db, task, task.version, 'in_progress', mode='manual',
            source_kind='task.approval_finished', actor=user['id'])
    recipient = author(db, task) or step.requested_by
    notify(db, task, 'task.approval_result', task.role, recipient,
        f"{ {'approved': 'Согласовано', 'rejected': 'Возвращено на доработку', 'skipped': 'Шаг пропущен'}[body.decision] }: {task.title}")
    log(db, user, 'task.approval_decided', {'id': task.id, 'step_id': step.id, 'round_no': step.round_no,
        'decision': body.decision, 'comment': body.comment, 'version': step.version})
    receipt(db, user, task, key, fingerprint)
    db.flush()
    return tasks.detail(db, user, task)
