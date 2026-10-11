"""Shared SQL task visibility policy; callers may aggregate or page safely."""
from sqlalchemy import select
from ..models import Task


def task_predicates(user):
    predicates = (Task.tenant_id == user['tenant_id'],)
    if not set(user['roles']) & {'head', 'admin', 'viewer'}:
        predicates += (Task.role.in_(user['roles']),)
    return predicates


def query_visible_tasks(user):
    return select(Task).where(*task_predicates(user))
