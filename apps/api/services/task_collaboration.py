"""Relations and mentions share the existing task transaction, ACL and audit."""
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from ..models import Audit, Notification, Task, TaskDependency, TaskMention, now
from ..workspace_models import Employee
from ..workspace_v2_models import WorkspaceTaskSchedule as Schedule
from ..security import permissions
from .audit import log
from .operations import claim
from .task_access import can_work
from .task_visibility import query_visible_tasks
from .team_assignment import lock_team

CLOSED = ('done', 'cancelled')


def writable(db, user, identity, version):
    from .platform_tasks import get
    lock_team(db, user['tenant_id'])
    task = get(db, user, identity, True)
    if not can_work(db, task, user): raise HTTPException(403, 'Нет права изменять задачу')
    if task.version != version: raise HTTPException(409, 'Задача изменилась. Обновите страницу')
    return task


def link(db, user, task):
    return {'id': task.id, 'title': task.title, 'status': task.status, 'version': task.version,
            'can_update': 'tasks.write' in permissions(user) and can_work(db, task, user)}


def relations(db, user, tasks):
    ids = [t.id for t in tasks]
    visible = query_visible_tasks(user)
    children = list(db.scalars(visible.where(Task.parent_id.in_(ids)).order_by(Task.created_at, Task.id)))
    edges = list(db.scalars(select(TaskDependency).where(TaskDependency.tenant_id == user['tenant_id'],
        or_(TaskDependency.task_id.in_(ids), TaskDependency.blocked_by_id.in_(ids)))))
    refs = {e.task_id for e in edges} | {e.blocked_by_id for e in edges}
    related = {t.id: t for t in db.scalars(visible.where(Task.id.in_(refs)))}
    return {t.id: {'parent_id': t.parent_id,
        'subtask_total': sum(c.parent_id == t.id for c in children),
        'subtask_done': sum(c.parent_id == t.id and c.status in CLOSED for c in children),
        'subtasks': [link(db, user, c) for c in children if c.parent_id == t.id],
        'blocked_by': [link(db, user, related[e.blocked_by_id]) for e in edges if e.task_id == t.id and e.blocked_by_id in related and related[e.blocked_by_id].status not in CLOSED],
        'blocks': [link(db, user, related[e.task_id]) for e in edges if e.blocked_by_id == t.id and e.task_id in related]}
        for t in tasks}


def parent_for_create(db, user, body):
    from .platform_tasks import get
    lock_team(db, user['tenant_id'])
    parent = get(db, user, body.parent_id, True)
    if not can_work(db, parent, user): raise HTTPException(403, 'Нет права изменять родительскую задачу')
    if parent.parent_id: raise HTTPException(409, 'Допустим один уровень подзадач')
    if parent.status in CLOSED: raise HTTPException(409, 'Сначала откройте родительскую задачу')
    if body.repeat: raise HTTPException(422, 'Повторение задаётся для родительской задачи')
    if body.role != parent.role: raise HTTPException(422, 'Роль подзадачи должна совпадать с родителем')
    if db.scalar(select(func.count()).select_from(Task).where(Task.tenant_id == parent.tenant_id, Task.parent_id == parent.id)) >= 50:
        raise HTTPException(409, 'Не больше 50 подзадач')
    claim(db, parent, parent.version)
    return parent


def ensure_can_close(db, task):
    db.scalar(select(Task.id).where(Task.tenant_id == task.tenant_id, Task.id == task.id).with_for_update())
    if db.scalar(select(Task.id).where(Task.tenant_id == task.tenant_id, Task.parent_id == task.id,
            Task.status.not_in(CLOSED)).limit(1)):
        raise HTTPException(409, 'Есть открытые подзадачи. Завершите их или нажмите «Закрыть все»')


def blocked(db, task):
    return bool(db.scalar(select(TaskDependency.id).join(Task,
        (Task.id == TaskDependency.blocked_by_id) & (Task.tenant_id == TaskDependency.tenant_id)).where(
        TaskDependency.tenant_id == task.tenant_id, TaskDependency.task_id == task.id, Task.status.not_in(CLOSED)).limit(1)))


def dependency(db, user, identity, body, remove=False):
    task = writable(db, user, identity, body.version)
    from .platform_tasks import get, detail
    other = get(db, user, body.blocked_by_id)
    edge = db.scalar(select(TaskDependency).where(TaskDependency.tenant_id == task.tenant_id,
        TaskDependency.task_id == task.id, TaskDependency.blocked_by_id == other.id))
    if not remove and edge is None:
        graph = {}
        for a, b in db.execute(select(TaskDependency.task_id, TaskDependency.blocked_by_id).where(TaskDependency.tenant_id == task.tenant_id)):
            graph.setdefault(a, []).append(b)
        seen, stack = set(), [other.id]
        while stack:
            current = stack.pop()
            if current == task.id: raise HTTPException(409, 'Зависимость создаёт цикл')
            if current not in seen:
                seen.add(current); stack.extend(graph.get(current, []))
        db.add(TaskDependency(tenant_id=task.tenant_id, task_id=task.id, blocked_by_id=other.id))
    elif remove and edge is not None: db.delete(edge)
    else: return detail(db, user, task)
    claim(db, task, task.version)
    log(db, user, 'task.dependency_removed' if remove else 'task.dependency_added', {'id': task.id, 'blocked_by_id': other.id})
    db.flush()
    return detail(db, user, task)


def completed(db, task):
    """Invoked by the shared transition writer, including approvals and v2."""
    from .task_mentions import employee_actor
    for dependent in db.scalars(select(Task).join(TaskDependency, (Task.id == TaskDependency.task_id) &
            (Task.tenant_id == TaskDependency.tenant_id)).where(TaskDependency.tenant_id == task.tenant_id,
            TaskDependency.blocked_by_id == task.id, Task.status.not_in(CLOSED))):
        person = db.scalar(select(Employee).where(Employee.tenant_id == task.tenant_id, Employee.id == dependent.assignee_id, Employee.active.is_(True)))
        actor = employee_actor(db, person) if person else None
        if not actor or not db.scalar(query_visible_tasks(actor).where(Task.id == dependent.id)): continue
        visible_blocker = db.scalar(query_visible_tasks(actor).where(Task.id == task.id)) is not None
        title = f'Блокирующая задача завершена: {task.title}'[:250] if visible_blocker else 'Блокирующая задача завершена'
        from .task_mentions import notify
        notify(db, dependent, person, 'task.unblocked', title)
        log(db, {'id': 'system:task-dependency', 'tenant_id': task.tenant_id}, 'task.dependency_completed', {'id': dependent.id, 'blocked_by_id': task.id})


def close_all(db, user, identity, body):
    from .platform_tasks import detail, patch
    from ..domains.platform_v3.core_schemas import TaskPatch
    task = writable(db, user, identity, body.version)
    for child in db.scalars(select(Task).where(Task.tenant_id == task.tenant_id, Task.parent_id == task.id,
            Task.status.not_in(CLOSED)).order_by(Task.id).with_for_update()):
        patch(db, user, child.id, TaskPatch(version=child.version, complete=True))
    return detail(db, user, task)


def convert(db, user, identity, body):
    from .platform_tasks import create, detail
    from ..domains.platform_v3.core_schemas import TaskCreate, ChecklistItem
    from .tasks_v2 import set_checklist
    task = writable(db, user, identity, body.version)
    if body.index >= len(task.checklist): raise HTTPException(422, 'Пункт не найден')
    if task.source != 'manual' and task.source != 'recurring': raise HTTPException(422, 'Чек-лист задаётся источником')
    step = task.checklist[body.index]
    if step.get('done'): raise HTTPException(422, 'Пункт уже выполнен')
    label = step['label'].strip()
    title = label[:200] if len(label) >= 3 else 'Пункт: '+label
    create(db, user, TaskCreate(title=title, description=label, role=task.role, assignee_id=task.assignee_id, parent_id=task.id))
    set_checklist(db, user, task, [ChecklistItem.model_validate(s) for i, s in enumerate(task.checklist) if i != body.index], task.version)
    log(db, user, 'task.checklist_converted', {'id': task.id, 'index': body.index})
    return detail(db, user, task)


def series(db, task):
    from .recurring_v2 import ref, view
    schedule = db.scalar(select(Schedule).where(Schedule.tenant_id == task.tenant_id, Schedule.id == task.schedule_id)) if task.schedule_id else None
    if schedule is None and task.source == 'recurring':
        schedule = next((s for s in db.scalars(select(Schedule).where(Schedule.tenant_id == task.tenant_id)) if ref(s) == task.object_ref), None)
    return view(schedule, {}, {}) if schedule else None


def repeat(db, user, task, body):
    from . import recurring_v2
    current = series(db, task)
    if task.parent_id: raise HTTPException(422, 'Повторение задаётся для родительской задачи')
    if not can_work(db, task, user): raise HTTPException(403, 'Нет права изменять задачу')
    if current:
        from ..domains.workspace_v2 import ScheduleEdit
        row = recurring_v2.edit(db, user, current['id'], ScheduleEdit(**body.model_dump(), version=current['version']))
        claim(db, task, task.version)
    else:
        row = recurring_v2.create(db, user, body)
        claim(db, task, task.version)
        task.schedule_id, task.schedule_on = row.id, recurring_v2.today()
        row.last_task_id = task.id
        from ..domains.business_calendar import calendar_for
        from datetime import timedelta
        row.next_on = recurring_v2.on_or_after(row, recurring_v2.today()+timedelta(days=1), calendar_for(db, task.tenant_id))
    log(db, user, 'task.series_changed', {'id': task.id, 'schedule_id': row.id, 'active': row.active})
    db.flush()
