"""Personal events, persisted in the caller's domain transaction."""
from sqlalchemy import select
from ..models import Notification, now
from ..workspace_models import Employee


def assigned(db, task):
    row = db.scalar(select(Notification).where(Notification.tenant_id == task.tenant_id,
        Notification.kind == 'task.assigned', Notification.object_ref == task.id, Notification.role == task.role))
    person = db.scalar(select(Employee).where(Employee.tenant_id == task.tenant_id, Employee.id == task.assignee_id)) if task.assignee_id else None
    if not person or not person.active or not person.subject:
        if row: row.resolved_at = now()
        return
    if row:
        row.subject, row.title = person.subject, f'Назначено вам: {task.title}'[:250]
        row.event_count += 1
        row.last_event_at, row.resolved_at = now(), None
    else:
        db.add(Notification(tenant_id=task.tenant_id, kind='task.assigned', object_ref=task.id,
            role=task.role, subject=person.subject, title=f'Назначено вам: {task.title}'[:250]))
