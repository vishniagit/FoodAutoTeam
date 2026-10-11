"""Shared task representation with optional tenant-scoped prefetched employee."""
from sqlalchemy import select
from ..workspace_models import Employee
from .task_access import _UNSET, can_work


def task_dict(task, db, user, *, employee=_UNSET):
    if employee is _UNSET:
        employee = db.scalar(select(Employee).where(Employee.id == task.assignee_id,
            Employee.tenant_id == user['tenant_id'])) if task.assignee_id else None
    local = employee if employee and employee.tenant_id == user['tenant_id'] else None
    return {'assignee_name': local.name if local else None,
            'can_update': can_work(db, task, user, employee=local),
            **{key: getattr(task, key) for key in ('id', 'title', 'role', 'status', 'priority', 'source',
               'due_at', 'version', 'object_ref', 'assignee_id', 'type_code', 'checklist', 'sla_snapshot')}}
