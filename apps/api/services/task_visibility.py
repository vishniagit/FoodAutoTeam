"""Shared SQL task visibility policy; callers may aggregate or page safely."""
from ..security import effective_roles, permissions
from sqlalchemy import or_, select
from sqlalchemy.orm import aliased
from ..models import Task

COMMITTEE_LAUNCH_SOURCE_PREFIX = 'committee_launch_'
INTEGRATION_REQUEST_SOURCE = 'integration.connection_request'


def task_predicates(user):
    predicates = (Task.tenant_id == user['tenant_id'],)
    if not effective_roles(user) & {'head', 'admin', 'viewer'}:
        role = Task.role.in_(effective_roles(user))
        if 'integrations.request' in permissions(user):
            role = or_(role, Task.source == INTEGRATION_REQUEST_SOURCE)
        predicates += (role,)
    parent = aliased(Task)
    parent_access = (parent.role.in_(effective_roles(user)) if not effective_roles(user) & {'head', 'admin', 'viewer'} else True)
    predicates += (or_(Task.parent_id.is_(None), select(parent.id).where(parent.id == Task.parent_id, parent.tenant_id == user['tenant_id'], parent_access).exists()),)
    return predicates


def query_visible_tasks(user):
    return select(Task).where(*task_predicates(user))
