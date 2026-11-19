"""Shared SQL task visibility policy; callers may aggregate or page safely."""
from ..security import effective_roles
from sqlalchemy import or_, select
from sqlalchemy.orm import aliased
from ..models import Task

COMMITTEE_LAUNCH_SOURCE_PREFIX = 'committee_launch_'


def task_predicates(user):
    predicates = (Task.tenant_id == user['tenant_id'],)
    if not effective_roles(user) & {'head', 'admin', 'viewer'}:
        predicates += (Task.role.in_(effective_roles(user)),)
    parent = aliased(Task)
    parent_access = (parent.role.in_(effective_roles(user)) if not effective_roles(user) & {'head', 'admin', 'viewer'} else True)
    predicates += (or_(Task.parent_id.is_(None), select(parent.id).where(parent.id == Task.parent_id, parent.tenant_id == user['tenant_id'], parent_access).exists()),)
    return predicates


def query_visible_tasks(user):
    return select(Task).where(*task_predicates(user))
