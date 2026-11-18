"""Shared SQL task visibility policy; callers may aggregate or page safely."""
from ..security import effective_roles
from sqlalchemy import select
from ..models import Task


def task_predicates(user):
    predicates = (Task.tenant_id == user['tenant_id'],)
    if not effective_roles(user) & {'head', 'admin', 'viewer'}:
        predicates += (Task.role.in_(effective_roles(user)),)
    return predicates


def query_visible_tasks(user):
    return select(Task).where(*task_predicates(user))
