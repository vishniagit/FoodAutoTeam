"""Versioned task screen operations using the existing visibility and writers."""
from ..security import effective_roles
from .role_policies import bases_for_codes
from datetime import date, datetime, time, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from ..models import Audit, SKU, Task, TaskApproval, now
from ..workspace_models import Employee
from ..security import ROLES, permissions
from . import attention_rules, customization, dd2_attention, platform_core as core, tasks_v2, task_transitions
from .audit import log
from .operations import claim
from .task_access import assignee, can_work
from .task_visibility import COMMITTEE_LAUNCH_SOURCE_PREFIX, query_visible_tasks
from .sla import utc
from . import task_collaboration as collaboration

TRANSITIONS = {'open': ('in_progress', 'cancelled'), 'in_progress': ('waiting', 'done', 'cancelled'),
               'waiting': ('done', 'in_progress', 'cancelled'), 'done': ('in_progress',), 'cancelled': ('in_progress',)}


def allowed_transitions(user, item):
    if item.get('source', '').startswith(COMMITTEE_LAUNCH_SOURCE_PREFIX): return []
    if item.get('approval_state') == 'in_review' or not item['can_update'] or 'tasks.write' not in permissions(user): return []
    return [s for s in TRANSITIONS.get(item['status'], ())
            if not (item.get('approval_state', 'none') == 'none' and (item.get('approval_required') or item['status'] == 'waiting') and
                    s in ('done', 'cancelled', 'in_progress') and 'tasks.approve' not in permissions(user))]


def approval_required(db, task):
    from ..task_transition_models import TaskTransitionFact
    return task.status == 'waiting' or bool(db.scalar(select(TaskTransitionFact.id).where(
        TaskTransitionFact.tenant_id == task.tenant_id, TaskTransitionFact.task_id == task.id,
        TaskTransitionFact.to_status == 'waiting').limit(1))) or bool(db.scalar(select(Audit.id).where(
        Audit.tenant_id==task.tenant_id,Audit.action=='task.status_changed',
        Audit.detail['id'].as_string()==task.id,Audit.detail['to'].as_string()=='waiting').limit(1)))


def check_transition(db, user, task, target):
    if task.approval_state == 'in_review':
        raise HTTPException(409, 'Завершите цепочку согласований')
    if task.approval_state == 'none' and approval_required(db, task) and target in ('done', 'cancelled', 'in_progress') and 'tasks.approve' not in permissions(user):
        raise HTTPException(403, 'После ожидания вернуть или закрыть задачу может только согласующий')
    if task.status in tasks_v2.CLOSED and target=='in_progress' and task.source!='manual' and task.object_ref is not None:
        if db.scalar(select(Task.id).where(Task.tenant_id==task.tenant_id,Task.source==task.source,
            Task.object_ref==task.object_ref,Task.id!=task.id,Task.status.in_(tasks_v2.ACTIVE)).limit(1)):
            raise HTTPException(409,'По этому случаю уже есть активная задача')


def present(user, item):
    transitions = allowed_transitions(user, item)
    return {**item, 'can_update': item['can_update'] and 'tasks.write' in permissions(user),
            'allowed_transitions': transitions,
            'can_complete': 'done' in transitions or (item['status'] == 'open' and 'in_progress' in transitions)}


def get(db, user, identity, lock=False):
    query = query_visible_tasks(user).where(Task.id == identity)
    task = db.scalar(query.with_for_update() if lock else query)
    if task is None: raise HTTPException(404, 'Задача не найдена')
    return task


def mine_condition(user):
    """Assigned to me, or created by me and still unassigned (otherwise a fresh task vanishes from «Мои»)."""
    own = select(Employee.id).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id'], Employee.active.is_(True))
    created = select(Audit.detail['id'].as_string()).where(Audit.tenant_id == user['tenant_id'],
        Audit.action == 'task.created', Audit.actor == user['id'])
    return or_(Task.assignee_id.in_(own), and_(Task.assignee_id.is_(None), Task.id.in_(created)))


def listing_query(db, user, *, scope='team', role='', source='', status='active', q='', due_from=None, due_until=None,
                  assignee_id='', overdue=False, preset='all', view='all', type_code='', custom_filters=()):
    core.authorize(user, 'tasks.read')
    query = query_visible_tasks(user)
    if type_code: query = query.where(Task.type_code == type_code)
    if view == 'mine': scope = 'mine'
    if view in ('approvals_mine', 'approvals_sent'):
        conditions = [TaskApproval.tenant_id == user['tenant_id'], TaskApproval.task_id == Task.id]
        if view == 'approvals_mine':
            conditions += [TaskApproval.status == 'pending', or_(TaskApproval.approver_user_id == user['id'], TaskApproval.approver_role.in_(effective_roles(user)))]
        else: conditions += [TaskApproval.requested_by == user['id']]
        query = query.where(select(TaskApproval.id).where(*conditions).exists())
    today = now().astimezone(tasks_v2.ZONE).date()
    tomorrow = datetime.combine(today + timedelta(days=1), time.min, tasks_v2.ZONE).astimezone(timezone.utc)
    if preset == 'inbox':
        query = query.where(mine_condition(user), Task.status.in_(tasks_v2.ACTIVE), or_(Task.due_at.is_(None), Task.status == 'open'))
    elif preset == 'today': query = query.where(Task.status.in_(tasks_v2.ACTIVE), Task.due_at < tomorrow)
    elif preset == 'upcoming': query = query.where(Task.status.in_(tasks_v2.ACTIVE), Task.due_at >= tomorrow,
        Task.due_at < datetime.combine(today + timedelta(days=15), time.min, tasks_v2.ZONE).astimezone(timezone.utc))
    elif preset == 'undated': query = query.where(Task.due_at.is_(None))
    if scope == 'mine':
        query = query.where(mine_condition(user))
    if role: query = query.where(Task.role == role)
    if source: query = query.where(Task.source == source)
    if assignee_id: query = query.where(Task.assignee_id == assignee_id)
    if overdue: query = query.where(Task.status.in_(tasks_v2.ACTIVE), Task.due_at < now())
    if status == 'active': query = query.where(Task.status.in_(tasks_v2.ACTIVE))
    elif status != 'all': query = query.where(Task.status == status)
    if due_from: query = query.where(Task.due_at >= datetime.combine(due_from, time.min, tasks_v2.ZONE).astimezone(timezone.utc))
    if due_until: query = query.where(Task.due_at < datetime.combine(due_until+timedelta(days=1), time.min, tasks_v2.ZONE).astimezone(timezone.utc))
    if due_from and due_until and due_from > due_until: raise HTTPException(422, 'Неверный диапазон сроков')
    from .search import contains_text
    if q: query = query.where(contains_text(db, (Task.title,), q))
    return query.where(*customization.value_filters(db, user, 'task', Task.id, custom_filters))


def listing(db, user, *, scope='team', role='', source='', status='active', q='', due_from=None, due_until=None,
            assignee_id='', overdue=False, sort='due', cursor=None, limit=50, preset='all', view='all', type_code='',
            only_attention=False, custom_filters=()):
    query = listing_query(db, user, scope=scope, role=role, source=source, status=status, q=q, due_from=due_from,
                          due_until=due_until, assignee_id=assignee_id, overdue=overdue, preset=preset, view=view,
                          type_code=type_code, custom_filters=custom_filters)
    settings = attention_rules.read(db, user)
    marks = {}
    if settings.rules['task_deadline'].enabled:
        marker = dd2_attention.task_marker(db, user, settings)
        deadlines = query.with_only_columns(Task.id, Task.status, Task.due_at).where(Task.due_at.is_not(None))
        for identity, state, due in db.execute(deadlines):
            if signal := marker({'status': state, 'due_at': due}):
                marks[identity] = signal
    if only_attention:
        query = query.where(Task.id.in_(marks))
    total = len(marks) if only_attention else db.scalar(select(func.count()).select_from(query.subquery()))
    descending = sort == 'newest'
    last_due = datetime(9999, 12, 31, tzinfo=timezone.utc)
    due_field = func.coalesce(Task.due_at, last_due)
    field = Task.created_at if descending else Task.priority if sort == 'priority' else due_field
    filters = [scope, role, source, status, q, due_from, due_until, sort, assignee_id, overdue, preset, view, type_code]
    if only_attention or custom_filters:
        filters.extend((only_attention, [f.model_dump() for f in custom_filters]))
    scope_key = core.cursor_scope(user, 'tasks', filters)
    key = core.decode_cursor(cursor, scope_key)
    if key is not None:
        try:
            if len(key) != (3 if sort == 'priority' else 2) or not all(isinstance(v, str) for v in key): raise ValueError()
            value = key[0] if sort == 'priority' else datetime.fromisoformat(key[0])
            if sort == 'priority':
                cursor_due = datetime.fromisoformat(key[1])
                if cursor_due.tzinfo is None: raise ValueError()
            elif value.tzinfo is None: raise ValueError()
        except ValueError: raise HTTPException(422, 'Неверный курсор задач') from None
        if sort == 'priority':
            query = query.where(or_(field > value, and_(field == value, due_field > cursor_due),
                and_(field == value, due_field == cursor_due, Task.id > key[2])))
        else: query = query.where(or_(field < value if descending else field > value, and_(field == value, Task.id > key[1])))
    # Lexical priority high -> normal is the business order.
    query = query.order_by(field.desc() if descending else field.asc(), *([due_field.asc()] if sort == 'priority' else []), Task.id)
    rows = list(db.scalars(query.limit(limit+1)))
    more, rows = len(rows) > limit, rows[:limit]
    skus, refs, staff = tasks_v2.lookups(db, user['tenant_id'], rows)
    from ..workspace_v2_models import WorkspaceProductDetail
    photos = dict(db.execute(select(WorkspaceProductDetail.sku_id, WorkspaceProductDetail.photo_url).where(
        WorkspaceProductDetail.tenant_id == user['tenant_id'], WorkspaceProductDetail.sku_id.in_(skus))).all())
    from ..task_transition_models import TaskTransitionFact
    waiting_ids = set(db.scalars(select(TaskTransitionFact.task_id).where(TaskTransitionFact.tenant_id==user['tenant_id'],
        TaskTransitionFact.task_id.in_([t.id for t in rows]),TaskTransitionFact.to_status=='waiting').distinct()))
    waiting_ids.update(db.scalars(select(Audit.detail['id'].as_string()).where(Audit.tenant_id==user['tenant_id'],
        Audit.action=='task.status_changed',Audit.detail['id'].as_string().in_([t.id for t in rows]),
        Audit.detail['to'].as_string()=='waiting').distinct()))
    comment_task = Audit.detail['id'].as_string()
    counts = dict(db.execute(select(comment_task, func.count()).where(
        Audit.tenant_id == user['tenant_id'], Audit.action == 'task.comment_added',
        comment_task.in_([t.id for t in rows])).group_by(comment_task)).all())
    approval_steps = list(db.scalars(select(TaskApproval).where(TaskApproval.tenant_id == user['tenant_id'],
        TaskApproval.task_id.in_([t.id for t in rows])).order_by(TaskApproval.round_no, TaskApproval.step_order)))
    def summary(task):
        chain = [s for s in approval_steps if s.task_id == task.id]
        round_no = max((s.round_no for s in chain), default=0)
        chain = [s for s in chain if s.round_no == round_no]
        return {'approval_state': task.approval_state, 'approval_total': len(chain),
            'approval_current': next((s.step_order for s in chain if s.status == 'pending'), len(chain))}
    relations = collaboration.relations(db, user, rows)
    items = [present(user, {**relations[t.id], **summary(t), **tasks_v2.item(db, user, t, utc(now()), skus, refs, staff),
                           'photo_url': photos.get(tasks_v2.sku_of(t, skus, refs)),
                           'labels': (t.sla_snapshot or {}).get('platform', {}).get('labels', []),
                           'comment_count': counts.get(t.id, 0), 'type_code': t.type_code, 'stage': t.stage,
                           'approval_required': t.status=='waiting' or t.id in waiting_ids}) for t in rows]
    for item in items:
        if signal := marks.get(item['id']):
            item['attention'] = signal
    def row_key(t):
        if sort == 'priority': return [t.priority, utc(t.due_at).isoformat() if t.due_at else last_due.isoformat(), t.id]
        v = getattr(t, 'created_at' if descending else 'priority' if sort == 'priority' else 'due_at')
        if v is None: v = datetime(9999, 12, 31, tzinfo=timezone.utc)
        return [v if isinstance(v, str) else utc(v).isoformat(), t.id]
    return {'items': items, 'total': total, 'attention_total': len(marks),
            'next_cursor': core.encode_cursor(scope_key, row_key(rows[-1])) if more else None}


def detail(db, user, task):
    data = tasks_v2.detail(db, user, task)
    # Legacy commercial decisions use null for free-form checklist keys.
    # The platform contract represents the same untyped key as an empty string.
    data['checklist'] = [{**item, 'key': item.get('key') or ''} for item in data['checklist']]
    data['history'] = [{'at': h['at'], 'text': ' → '.join(v for v in (h.get('from'), h.get('to')) if v), 'actor': h.get('who'),
                        'lines': [h['how']]} for h in data['history']]
    comments = db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.action == 'task.comment_added',
        Audit.detail['id'].as_string() == task.id).order_by(Audit.created_at, Audit.id))
    names = dict(db.execute(select(Employee.subject, Employee.name).where(Employee.tenant_id == user['tenant_id'])).all())
    edits = list(db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.action == 'task.comment_edited',
        Audit.detail['id'].as_string() == task.id).order_by(Audit.created_at, Audit.id)))
    latest = {e.detail['comment_id']: e.detail for e in edits}
    data['comments'] = [{'id': c.id, 'at': c.created_at, 'author': names.get(c.actor, c.actor),
        'text': latest.get(c.id, c.detail)['text'], 'mention_ids': latest.get(c.id, c.detail).get('mention_ids', []),
        'can_edit': c.actor == user['id'] and can_work(db, task, user)} for c in comments]
    data.update(collaboration.relations(db, user, [task])[task.id])
    data['series'] = collaboration.series(db, task)
    for event in db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'],
            Audit.action.in_(('task.checklist_changed', 'task.comment_added', 'task.fields_changed')),
            Audit.detail['id'].as_string() == task.id).order_by(Audit.created_at, Audit.id)):
        data['history'].append({'at': event.created_at, 'text': {'task.checklist_changed':'Изменён чек-лист','task.comment_added':'Добавлен комментарий','task.fields_changed':'Изменены поля задачи'}[event.action],
                                'actor': names.get(event.actor, event.actor), 'lines': []})
    data['history'].sort(key=lambda event: utc(event['at']).isoformat() if not isinstance(event['at'], str) else event['at'])
    context = data.get('context') or {}
    lines = [f"{f['label']}: {f['value']}" for f in context.get('facts', [])]
    lines.extend(v for v in (context.get('quote'), context.get('title')) if v)
    lines.extend(context.get('lines', []))
    metadata = (task.sla_snapshot or {}).get('platform', {})
    data['labels'] = metadata.get('labels', [])
    data['type_code'], data['stage'] = task.type_code, task.stage
    data['comment_count'] = len(data['comments'])
    data['description'] = metadata.get('description') or '\n'.join(lines) or None
    data['description_reason'] = None if data['description'] else 'нет данных: у задачи нет описания в источнике'
    from .task_approvals import present as approval_detail
    return present(user, {**data, **approval_detail(db, user, task), 'approval_required': approval_required(db, task)})


def filter_options(db, user):
    core.authorize(user, 'tasks.read')
    visible = query_visible_tasks(user)
    ids = visible.with_only_columns(Task.assignee_id).order_by(None)
    staff = db.scalars(select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.id.in_(ids)).order_by(Employee.name, Employee.id))
    from .workload_v2 import source_name
    sources = db.scalars(visible.with_only_columns(Task.source).order_by(Task.source).distinct())
    return {'assignees': [{'value': e.id, 'label': e.name} for e in staff],
            'people': [{'id': e.id, 'name': e.name, 'roles': sorted(bases_for_codes(db, user['tenant_id'], e.roles)), 'is_self': e.subject == user['id'], 'subject': e.subject}
                       for e in db.scalars(select(Employee).where(Employee.tenant_id == user['tenant_id'],
                           Employee.active.is_(True), Employee.subject.is_not(None)).order_by(Employee.name, Employee.id))
                       if effective_roles(user) & {'head', 'admin'} or bases_for_codes(db, user['tenant_id'], e.roles) & effective_roles(user)],
            'sources': [{'value': s, 'label': 'Поставлена вручную' if s == 'manual' else source_name(s)} for s in sources]}


def due(value):
    today = now().astimezone(tasks_v2.ZONE).date()
    if not today <= value <= today+timedelta(days=365): raise HTTPException(422, 'Срок от сегодня до года вперёд')
    return datetime.combine(value, time(18), tasks_v2.ZONE).astimezone(timezone.utc)


def create(db, user, body):
    core.authorize(user, 'tasks.write')
    parent = collaboration.parent_for_create(db, user, body) if body.parent_id else None
    if body.role not in ROLES: raise HTTPException(422, 'Неизвестная роль')
    manager = bool(effective_roles(user) & {'head', 'admin'})
    if not manager and body.role not in effective_roles(user): raise HTTPException(403, 'Можно создавать задачи только своей роли')
    if body.assignee_id:
        person = assignee(db, body.assignee_id, body.role, user['tenant_id'])
        if not manager and person.subject != user['id']: raise HTTPException(403, 'Можно назначить задачу только себе')
    if body.sku_id and not db.scalar(select(SKU.id).where(SKU.tenant_id == user['tenant_id'], SKU.id == body.sku_id)):
        raise HTTPException(404, 'Товар не найден')
    chosen = body.assignee_id
    if not chosen and 'assignee_id' not in body.model_fields_set:
        # No assignee given: the author takes it when they work in that role.
        chosen = next((e.id for e in db.scalars(select(Employee).where(Employee.tenant_id == user['tenant_id'],
            Employee.subject == user['id'], Employee.active.is_(True))) if body.role in bases_for_codes(db, user['tenant_id'], e.roles or [])), None)
    from .company_task_types import defaults as company_type
    kind = company_type(db, user['tenant_id'], getattr(body, 'type_code', None))
    due_on = body.due_on
    if due_on is None and 'due_on' not in body.model_fields_set and kind is not None and kind.due_days is not None:
        due_on = now().astimezone(tasks_v2.ZONE).date() + timedelta(days=kind.due_days)
    task = Task(tenant_id=user['tenant_id'], title=body.title, role=body.role, source='manual', status='open',
                priority=body.priority, assignee_id=chosen if not parent else parent.assignee_id, object_ref=body.sku_id, parent_id=parent.id if parent else None, due_at=due(due_on) if due_on else None,
                sla_snapshot={'platform': {'labels': clean_labels(body.labels), 'description': body.description}})
    if kind is not None:
        task.type_code, task.stage = kind.code, (kind.stages[0] if kind.stages else None)
        task.checklist = [{'key': f'step_{i+1}', 'label': text, 'done': False} for i, text in enumerate(kind.checklist)]
    db.add(task)
    task_transitions.record_created(db, task, mode='manual', source_kind='task.manual_creation', actor=user['id'])
    log(db, user, 'task.created', {'id': task.id, 'title': task.title, 'role': task.role, 'assignee_id': task.assignee_id})
    from .personal_notifications import assigned
    assigned(db, task)
    if body.repeat: collaboration.repeat(db, user, task, body.repeat)
    return detail(db, user, task)


def patch(db, user, identity, body):
    core.authorize(user, 'tasks.write')
    fields = body.model_fields_set
    from .team_assignment import lock_team
    lock_team(db, user['tenant_id'])
    # Follow the established employee -> task lock order.
    person = None
    if 'assignee_id' in fields and body.assignee_id:
        person = db.scalar(select(Employee).where(Employee.id == body.assignee_id,
            Employee.tenant_id == user['tenant_id']).with_for_update())
        if person is None: raise HTTPException(404, 'Сотрудник не найден')
    task = get(db, user, identity, True)
    if task.source.startswith(COMMITTEE_LAUNCH_SOURCE_PREFIX):
        raise HTTPException(409, 'Измените срок или состояние в плане запуска')
    if task.version != body.version: raise HTTPException(409, 'Задача изменилась. Обновите страницу')
    if 'assignee_id' in fields:
        if 'team.write' not in permissions(user) and (not person or person.subject != user['id'] or
                task.role not in effective_roles(user) or task.assignee_id not in (None, person.id)):
            raise HTTPException(403, 'Можно взять только свободную задачу своей роли на себя')
        if person: assignee(db, person.id, task.role, user['tenant_id'])
        if task.status in tasks_v2.CLOSED: raise HTTPException(422, 'Закрытая задача не переназначается')
    # Check work rights before any reassignment, so an assignment cannot grant
    # permission to mutate somebody else's task in the same request.
    if fields - {'version', 'assignee_id'} and not can_work(db, task, user):
        raise HTTPException(403, 'Задача назначена другому сотруднику')
    if (body.status == 'in_progress' or body.complete) and collaboration.blocked(db, task) and not body.start_blocked:
        raise HTTPException(409, 'Задача ждёт блокирующую. Подтвердите «Всё равно начать»')
    if body.complete:
        # Quick completion composes the established writers in the route's one
        # transaction. It does not alter the ordinary transition graph.
        if task.status not in ('open', 'in_progress', 'waiting'):
            raise HTTPException(422, 'Задача уже закрыта')
        for target in (('in_progress', 'done') if task.status == 'open' else ('done',)):
            check_transition(db, user, task, target)
            before = task.status
            task_transitions.change_status(db, task, task.version, target, mode='manual',
                source_kind='task.manual_transition', actor=user['id'], allow_blocked=bool(body.start_blocked))
            log(db, user, 'task.status_changed', {'id': task.id, 'from': before, 'to': target})
        return detail(db, user, task)
    # Each reused writer consumes the current version within one transaction.
    if 'checklist' in fields: tasks_v2.set_checklist(db, user, task, body.checklist, task.version)
    if 'due_on' in fields:
        if body.due_on is None:
            if task.source != 'manual' or task.status in tasks_v2.CLOSED:
                raise HTTPException(422, 'Срок можно убрать только у активной ручной задачи')
            before = task.due_at.isoformat() if task.due_at else None
            claim(db, task, task.version)
            task.due_at = None
            log(db, user, 'task.due_changed', {'id': task.id, 'before': before, 'after': None})
        else: tasks_v2.reschedule(db, user, task, body.due_on, task.version)
    editable = fields & {'title', 'description', 'priority', 'labels', 'sku_id'}
    if editable:
        if task.status in tasks_v2.CLOSED: raise HTTPException(422, 'Закрытая задача не редактируется')
        if 'sku_id' in editable and task.source != 'manual':
            raise HTTPException(422, 'Связь автоматической задачи определяет источник')
        if body.sku_id and not db.scalar(select(SKU.id).where(SKU.tenant_id == user['tenant_id'], SKU.id == body.sku_id)):
            raise HTTPException(404, 'Товар не найден')
        before = {'title': task.title, 'priority': task.priority, 'object_ref': task.object_ref,
                  'platform': (task.sla_snapshot or {}).get('platform', {})}
        claim(db, task, task.version)
        if 'title' in editable:
            if len(body.title.strip()) < 3: raise HTTPException(422, 'Заголовок от трёх символов')
            task.title = body.title.strip()
        if 'priority' in editable: task.priority = body.priority
        if 'sku_id' in editable: task.object_ref = body.sku_id
        metadata = dict((task.sla_snapshot or {}).get('platform', {}))
        if 'description' in editable: metadata['description'] = body.description
        if 'labels' in editable: metadata['labels'] = clean_labels(body.labels)
        task.sla_snapshot = {**(task.sla_snapshot or {}), 'platform': metadata}
        log(db, user, 'task.fields_changed', {'id': task.id, 'before': before,
            'after': {'title': task.title, 'priority': task.priority, 'object_ref': task.object_ref, 'platform': metadata}})
    if 'status' in fields:
        if body.status not in TRANSITIONS[task.status]: raise HTTPException(422, 'Недопустимый переход')
        check_transition(db, user, task, body.status)
        before = task.status
        task_transitions.change_status(db, task, task.version, body.status, mode='manual',
                                       source_kind='task.manual_transition', actor=user['id'], allow_blocked=bool(body.start_blocked))
        log(db, user, 'task.status_changed', {'id': task.id, 'from': before, 'to': task.status})
    if 'assignee_id' in fields:
        before = task.assignee_id
        claim(db, task, task.version)
        task.assignee_id = body.assignee_id
        log(db, user, 'task.assigned', {'id': task.id, 'before': before, 'after': task.assignee_id})
        if before != task.assignee_id:
            from .personal_notifications import assigned
            assigned(db, task)
    return detail(db, user, task)


def comment(db, user, identity, body):
    core.authorize(user, 'tasks.write')
    task = get(db, user, identity, True)
    if not can_work(db, task, user): raise HTTPException(403, 'Задача назначена другому сотруднику')
    from . import task_mentions
    task_mentions.validate(db, user, task, body.mention_ids)
    claim(db, task, body.version)
    # Comments are append-only audit entries, stored in the same transaction.
    event = Audit(tenant_id=user['tenant_id'], actor=user['id'], action='task.comment_added',
                  detail={'id': task.id, 'text': body.text, 'mention_ids': sorted(set(body.mention_ids)), 'version': task.version})
    db.add(event); db.flush()
    task_mentions.save(db, user, task, event.id, body.mention_ids)
    return {'mention_ids': body.mention_ids, 'can_edit': True, 'id': event.id, 'at': event.created_at, 'author': event.actor, 'text': body.text, 'version': task.version}


def clean_labels(labels):
    result = list(dict.fromkeys(label.strip().removeprefix('#') for label in labels))
    if any(not label or len(label) > 60 for label in result):
        raise HTTPException(422, 'Метка: от 1 до 60 символов')
    return result


def assortment_milestone(db, user, plan_id, kind, title, role, assignee_id, deadline, href):
    """Create a domain-owned task in the launch decision's transaction."""
    from .personal_notifications import assigned
    source = COMMITTEE_LAUNCH_SOURCE_PREFIX + kind
    query = select(Task).where(Task.tenant_id == user['tenant_id'], Task.source == source, Task.object_ref == plan_id)
    if kind.startswith('pp3_'):
        query = query.where(Task.status.not_in(('done', 'cancelled')))
    task = db.scalar(query.order_by(Task.created_at).limit(1))
    if task:
        return task
    task = Task(tenant_id=user['tenant_id'], title=title[:200], source=source, object_ref=plan_id, role=role,
                assignee_id=assignee_id, due_at=deadline, sla_snapshot={'committee_launch': {'href': href}})
    db.add(task)
    task_transitions.record_created(db, task, mode='domain_condition', source_kind=source, actor=user['id'])
    if not kind.startswith('review_'):
        assigned(db, task)
    return task


def finish_assortment_task(db, user, identity, kind):
    source = COMMITTEE_LAUNCH_SOURCE_PREFIX + kind
    task = db.scalar(select(Task).where(Task.tenant_id == user['tenant_id'], Task.source == source,
        Task.object_ref == identity, Task.status.not_in(('done', 'cancelled'))).with_for_update())
    if task:
        task_transitions.change_status(db, task, task.version, 'done', mode='domain_condition',
                                       source_kind=source, actor=user['id'])
