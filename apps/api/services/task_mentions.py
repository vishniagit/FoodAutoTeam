"""Stable employee references; edits append audit records and notify once."""
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Audit, Notification, Task, TaskMention, now
from ..workspace_models import Employee
from ..security import effective_roles, enabled_actor, permissions
from .task_visibility import query_visible_tasks
from .role_policies import bases_for_codes


def employee_actor(db, person):
    if not person.active or not person.subject: return None
    try:
        actor = enabled_actor(db, {'id': person.subject, 'tenant_id': person.tenant_id, 'roles': person.roles, 'demo': False})
        actor['roles'] = sorted(set(actor['roles']) & set(person.roles))
        from .access_scope_guard import bind_effective_actor
        from .access_policy_runtime import resolve
        actor = bind_effective_actor(actor, resolve(db, actor))
        return actor if 'tasks.read' in permissions(actor) else None
    except HTTPException: return None


def visible_people(db, user, task):
    items = []
    for person in db.scalars(select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.active.is_(True),
            Employee.subject.is_not(None)).order_by(Employee.name, Employee.id)):
        if not effective_roles(user) & {'head', 'admin'} and not bases_for_codes(db, person.tenant_id, person.roles) & effective_roles(user): continue
        actor = employee_actor(db, person)
        items.append({'id': person.id, 'name': person.name,
                      'can_mention': bool(actor and db.scalar(query_visible_tasks(actor).where(Task.id == task.id)))})
    return {'items': items}


def validate(db, user, task, ids):
    allowed = {p['id']: p for p in visible_people(db, user, task)['items']}
    for identity in set(ids):
        if identity not in allowed or not allowed[identity]['can_mention']:
            raise HTTPException(422, 'Упоминание не создано: нет доступа к задаче')


def notify(db, task, person, kind, title):
    # Legacy notification uniqueness includes role. Personal events have a
    # stable recipient discriminator and always carry a subject ACL.
    role = 'person:' + person.id
    row = db.scalar(select(Notification).where(Notification.tenant_id == task.tenant_id,
        Notification.kind == kind, Notification.object_ref == task.id, Notification.role == role).with_for_update())
    if row:
        row.event_count += 1
        row.title, row.last_event_at, row.resolved_at = title[:250], now(), None
    else:
        row = Notification(tenant_id=task.tenant_id, kind=kind, object_ref=task.id, role=role,
                           subject=person.subject, title=title[:250])
        db.add(row)
    return row


def save(db, user, task, comment_id, ids):
    validate(db, user, task, ids)
    prior = set(db.scalars(select(TaskMention.employee_id).where(TaskMention.tenant_id == task.tenant_id,
        TaskMention.comment_id == comment_id)))
    for identity in set(ids) - prior:
        person = db.get(Employee, identity)
        db.add(TaskMention(tenant_id=task.tenant_id, task_id=task.id, comment_id=comment_id, employee_id=identity))
        notify(db, task, person, 'task.mention', 'Вас упомянули: '+task.title)
        from .task_telegram import enqueue_mention
        enqueue_mention(db, task, person, comment_id)


def edit_comment(db, user, identity, comment_id, body):
    from .task_collaboration import writable
    from .operations import claim
    task = writable(db, user, identity, body.version)
    original = db.scalar(select(Audit).where(Audit.id == comment_id, Audit.tenant_id == task.tenant_id,
        Audit.action == 'task.comment_added', Audit.detail['id'].as_string() == task.id))
    if original is None: raise HTTPException(404, 'Комментарий не найден')
    if original.actor != user['id']: raise HTTPException(403, 'Можно редактировать только свой комментарий')
    validate(db, user, task, body.mention_ids)
    claim(db, task, task.version)
    save(db, user, task, original.id, body.mention_ids)
    db.add(Audit(tenant_id=task.tenant_id, actor=user['id'], action='task.comment_edited',
        detail={'id': task.id, 'comment_id': original.id, 'text': body.text, 'mention_ids': sorted(set(body.mention_ids))}))
    db.flush()
    return {'id': original.id, 'at': original.created_at, 'author': user['id'], 'text': body.text,
            'mention_ids': body.mention_ids, 'can_edit': True, 'version': task.version}
