"""Customers and deals: deals by stage with amounts, dates and the next step,
the history of calls, meetings and notes, and customers with their deals.
Writes go through /crm/customers, /crm/deals and /crm/deals/{id}/activities."""
from decimal import Decimal
from sqlalchemy import select
from ..models import Task
from ..workspace_models import Customer, Deal, CRMActivity
from ..security import permissions
from .employee_references import referenced_employees
from .task_access import can_work
from .tasks_v2 import ZONE
from ..models import now

STAGES = {'new': 'Новая', 'qualified': 'Интерес подтверждён', 'proposal': 'Отправлено предложение', 'negotiation': 'Переговоры', 'won': 'Выиграна', 'lost': 'Проиграна'}
NEXT = {'new': 'qualified', 'qualified': 'proposal', 'proposal': 'negotiation', 'negotiation': 'won'}
KINDS = {'note': 'Заметка', 'call': 'Звонок', 'meeting': 'Встреча'}
OWNERS = {'marketplace_manager': 'Менеджер маркетплейсов', 'product_manager': 'Продакт-менеджер'}


def listing(db, user):
    tenant, today = user['tenant_id'], now().astimezone(ZONE).date()
    customers = list(db.scalars(select(Customer).where(Customer.tenant_id == tenant).order_by(Customer.name)))
    names = {c.id: c.name for c in customers}
    deals = list(db.scalars(select(Deal).where(Deal.tenant_id == tenant).order_by(Deal.expected_on)))
    acts = {}
    for a in db.scalars(select(CRMActivity).where(CRMActivity.tenant_id == tenant).order_by(CRMActivity.created_at.desc())):
        acts.setdefault(a.deal_id, []).append(a)
    tasks = {t.id: t for t in db.scalars(select(Task).where(Task.tenant_id == tenant, Task.id.in_([a.task_id for x in acts.values() for a in x if a.task_id])))}
    people = referenced_employees(db, tenant, [d.assignee_id for d in deals] + [a.actor for x in acts.values() for a in x])
    items = []
    for d in deals:
        open_ = d.stage not in ('won', 'lost')
        history = [{'id': a.id, 'kind': a.kind, 'kind_name': KINDS.get(a.kind, a.kind), 'text': a.text, 'at': a.created_at.isoformat(),
                    'who': people[a.actor].name if a.actor in people else None,
                    'task': {'id': a.task_id, 'open': tasks[a.task_id].status not in ('done', 'cancelled'), 'due': tasks[a.task_id].due_at.isoformat() if tasks[a.task_id].due_at else None}
                    if a.task_id in tasks else None} for a in acts.get(d.id, [])]
        items.append({'id': d.id, 'version': d.version, 'title': d.title, 'customer_id': d.customer_id, 'customer': names.get(d.customer_id, 'Клиент удалён'),
                      'amount': str(d.amount), 'stage': d.stage, 'stage_name': STAGES.get(d.stage, d.stage), 'next': NEXT.get(d.stage), 'next_name': STAGES.get(NEXT.get(d.stage)),
                      'expected_on': d.expected_on.isoformat(), 'late': open_ and d.expected_on < today, 'owner_role': d.owner_role, 'owner_name': OWNERS.get(d.owner_role, d.owner_role),
                      'assignee_id': d.assignee_id, 'assignee': people[d.assignee_id].name if d.assignee_id in people else None, 'loss_reason': d.loss_reason,
                      'can': can_work(db, Task(role=d.owner_role, assignee_id=d.assignee_id), user, employee=people.get(d.assignee_id)) and 'crm.write' in permissions(user),
                      'history': history, 'open_steps': sum(1 for h in history if h['task'] and h['task']['open'])})
    rank = {'negotiation': 0, 'proposal': 1, 'qualified': 2, 'new': 3, 'won': 4, 'lost': 5}
    items.sort(key=lambda i: (rank.get(i['stage'], 9), i['expected_on']))
    by = {}
    for i in items: by.setdefault(i['customer_id'], []).append(i)
    money = lambda rows: str(sum((Decimal(i['amount']) for i in rows), Decimal(0)))
    live = [i for i in items if i['stage'] not in ('won', 'lost')]
    return {'deals': items, 'customers': [{'id': c.id, 'version': c.version, 'name': c.name, 'company': c.company, 'email': c.email, 'phone': c.phone, 'source': c.source, 'note': c.note,
                                           'active': c.active, 'deals': len(by.get(c.id, [])), 'open_amount': money([i for i in by.get(c.id, []) if i['stage'] not in ('won', 'lost')]),
                                           'won_amount': money([i for i in by.get(c.id, []) if i['stage'] == 'won'])} for c in customers],
            'summary': {'open': len(live), 'open_amount': money(live), 'late': sum(i['late'] for i in live), 'won_amount': money([i for i in items if i['stage'] == 'won'])},
            'stages': [{'key': k, 'name': v} for k, v in STAGES.items()], 'owners': [{'key': k, 'name': v} for k, v in OWNERS.items()],
            'today': today.isoformat(), 'can': {'write': 'crm.write' in permissions(user)}}
