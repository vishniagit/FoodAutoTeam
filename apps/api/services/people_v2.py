"""Team members on one screen: who works here, in which roles, whether they can
sign in, how much open work they hold, and what each role is allowed to change.
Writes go through the /employees endpoints."""
from datetime import timedelta
from sqlalchemy import select
from ..models import Task, now
from ..workspace_models import Employee
from ..security import ROLES, PERMISSIONS, permissions
from .sla import utc

# What a role may change, in words, by the permission that allows it.
AREAS = {'catalog.write': 'товары', 'content.write': 'контент карточек', 'design.write': 'дизайн', 'ideas.write': 'идеи новинок',
         'samples.write': 'образцы', 'suppliers.write': 'поставщиков', 'procurement.write': 'закупки и склад', 'procurement.order.write': 'заказы поставщикам',
         'sales.write': 'цены и продажи', 'reviews.write': 'отзывы и вопросы', 'crm.write': 'покупателей', 'compliance.write': 'документы и сертификаты',
         'finance.write': 'финансы', 'team.write': 'команду и доступ', 'automation.write': 'автоматизацию'}
SEES = {'finance.read': 'финансы', 'audit.read': 'журнал действий', 'marketplace_reports.read': 'отчёты площадок'}
WORK = [r for r in ROLES if r != 'viewer']


def role_view(role):
    allowed = PERMISSIONS[role]
    return {'key': role, 'name': ROLES[role], 'changes': [v for k, v in AREAS.items() if k in allowed],
            'sees': [v for k, v in SEES.items() if k in allowed and not (k == 'finance.read' and 'finance.write' in allowed)],
            'approves': role in ('head', 'admin')}


def listing(db, user):
    tenant = user['tenant_id']
    writer = 'team.write' in permissions(user)
    at = now()
    people = list(db.scalars(select(Employee).where(Employee.tenant_id == tenant).order_by(Employee.active.desc(), Employee.name)))
    opened = list(db.scalars(select(Task).where(Task.tenant_id == tenant, Task.status.not_in(('done', 'cancelled')))))
    closed = list(db.scalars(select(Task.assignee_id).where(Task.tenant_id == tenant, Task.status == 'done', Task.assignee_id.is_not(None), Task.updated_at >= at-timedelta(days=30))))
    items = []
    for e in people:
        mine = [t for t in opened if t.assignee_id == e.id]
        by_role = {}
        for t in mine: by_role[t.role] = by_role.get(t.role, 0)+1
        item = {'id': e.id, 'version': e.version, 'name': e.name, 'roles': e.roles, 'role_names': [ROLES.get(r, r) for r in e.roles], 'active': e.active,
                'linked': bool(e.subject), 'is_self': e.subject == user['id'], 'open': len(mine), 'overdue': sum(bool(t.due_at and utc(t.due_at) < at) for t in mine),
                'done_30': closed.count(e.id), 'open_by_role': by_role}
        if writer: item['subject'] = e.subject
        items.append(item)
    roles = []
    for r in WORK:
        queue = [t for t in opened if t.role == r]
        roles.append({**role_view(r), 'people': [e.name for e in people if e.active and r in (e.roles or [])],
                      'open': len(queue), 'free': sum(t.assignee_id is None for t in queue)})
    return {'items': items, 'roles': roles, 'uncovered': [r['key'] for r in roles if r['open'] and not r['people']],
            'active': sum(e.active for e in people), 'can': {'write': writer}}
