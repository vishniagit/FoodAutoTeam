"""Time spent on tasks, in words: who worked how long on a task, and where the
team's hours went over a period. Entries are the effort records (task_efforts);
writing goes through /effort/measurements, which checks access and dates."""
from ..security import effective_roles
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import select
from ..effort_models import TaskEffort
from ..models import Task, now
from ..workspace_models import Employee
from ..security import permissions
from .task_access import can_work
from .task_visibility import task_predicates
from ..domains.task_types import CATALOG


def manager(user):
    return bool(effective_roles(user) & {'head', 'admin'})


def people(db, tenant):
    return {e.subject: e.name for e in db.scalars(select(Employee).where(Employee.tenant_id == tenant, Employee.subject.is_not(None)))}


def minutes(value):
    return int(Decimal(value).to_integral_value())


def for_task(db, user, task):
    """Entries on one task: a manager sees everyone's, others see their own."""
    query = select(TaskEffort).where(TaskEffort.tenant_id == user['tenant_id'], TaskEffort.task_id == task.id, TaskEffort.status == 'active')
    if not manager(user): query = query.where(TaskEffort.actor == user['id'])
    rows = list(db.scalars(query.order_by(TaskEffort.worked_on.desc(), TaskEffort.created_at.desc())))
    names = people(db, user['tenant_id'])
    items = [{'id': r.id, 'version': r.version, 'worked_on': r.worked_on.isoformat(), 'minutes': minutes(r.minutes), 'note': r.source_note,
              'who': names.get(r.actor) or ('Вы' if r.actor == user['id'] else 'Сотрудник без профиля'), 'mine': r.actor == user['id'],
              'final': r.final_for_task, 'can_void': 'tasks.write' in permissions(user) and (manager(user) or r.actor == user['id'])} for r in rows]
    return {'items': items, 'total': sum(i['minutes'] for i in items), 'final': any(i['final'] for i in items),
            'scope': 'all' if manager(user) else 'own', 'today': now().date().isoformat(), 'from': task.created_at.date().isoformat(),
            'can_add': 'tasks.write' in permissions(user) and can_work(db, task, user) and task.status != 'cancelled',
            'task_version': task.version, 'task_done': task.status == 'done'}


def report(db, user, days):
    """Where the hours went over the last `days` days: by person, by kind of work, and the longest tasks."""
    today = now().date(); start = today - timedelta(days=days - 1)
    query = select(TaskEffort).where(TaskEffort.tenant_id == user['tenant_id'], TaskEffort.status == 'active', TaskEffort.worked_on >= start, TaskEffort.worked_on <= today)
    if not manager(user): query = query.where(TaskEffort.actor == user['id'])
    rows = list(db.scalars(query))
    names = people(db, user['tenant_id'])
    visible = {t.id: t for t in db.scalars(select(Task).where(*task_predicates(user), Task.id.in_({r.task_id for r in rows})))} if rows else {}
    by_person, by_kind, by_task, by_day = {}, {}, {}, {}
    for r in rows:
        m = minutes(r.minutes)
        who = names.get(r.actor) or ('Вы' if r.actor == user['id'] else 'Сотрудник без профиля')
        p = by_person.setdefault(r.actor, {'who': who, 'minutes': 0, 'tasks': set()})
        p['minutes'] += m; p['tasks'].add(r.task_id)
        kind = CATALOG[r.type_code]['title'] if r.type_code in CATALOG else 'Задачи без шаблона' if r.type_code in ('manual', '') else 'Задачи от правил и процессов'
        k = by_kind.setdefault(kind, {'kind': kind, 'minutes': 0, 'tasks': set()})
        k['minutes'] += m; k['tasks'].add(r.task_id)
        t = by_task.setdefault(r.task_id, {'id': r.task_id, 'title': (visible[r.task_id].title if r.task_id in visible else (r.task_snapshot or {}).get('title') or 'Задача'),
                                           'open': r.task_id in visible, 'status': visible[r.task_id].status if r.task_id in visible else None, 'minutes': 0})
        t['minutes'] += m
        by_day[r.worked_on] = by_day.get(r.worked_on, 0) + m
    flat = lambda d: [{**v, 'tasks': len(v['tasks'])} for v in d.values()]
    return {'days': days, 'start': start.isoformat(), 'end': today.isoformat(), 'scope': 'all' if manager(user) else 'own',
            'total': sum(by_day.values()), 'entries': len(rows), 'tasks': len(by_task),
            'people': sorted(flat(by_person), key=lambda x: -x['minutes']), 'kinds': sorted(flat(by_kind), key=lambda x: -x['minutes']),
            'top': sorted(by_task.values(), key=lambda x: -x['minutes'])[:10],
            'daily': [{'day': (start + timedelta(days=i)).isoformat(), 'minutes': by_day.get(start + timedelta(days=i), 0)} for i in range(days)]}
