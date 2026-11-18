"""Team processes: how a piece of work is done, step by step, each step with a
responsible role and the days it takes. Launching a process sets one task per
step with deadlines one after another; the screen follows each launch by the
state of those tasks."""
from ..security import effective_roles
from datetime import date
from uuid import UUID
from hashlib import sha256
import json
from typing import Annotated
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update, text
from ..models import Task, now
from ..workspace_models import Employee
from ..security import ROLES, permissions
from ..workspace_v2_models import WorkspaceProcess as Process, WorkspaceProcessRun as Run
from .task_transitions import record_created, change_status
from .tasks_v2 import ACTIVE, STATUS
from .recurring_v2 import today, deadline
from .audit import log
from ..knowledge_models import KnowledgeDocument as Doc, KnowledgeVersion as DocVersion

SOURCE = 'process'


class StepInput(BaseModel):
    key: str = Field(pattern=r'^s[0-9]{1,3}$')
    title: str = Field(min_length=2, max_length=150)
    role: str = Field(max_length=40)
    days: int = Field(ge=0, le=60)
    note: str = Field(default='', max_length=2000)
    checklist: list[Annotated[str, Field(max_length=200)]] = Field(default_factory=list, max_length=20)
    doc: str = Field(default='', max_length=80)
    result_required: bool = False
    result_label: str = Field(default='', max_length=200)


class ProcessInput(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    purpose: str = Field(default='', max_length=2000)
    trigger: str = Field(default='', max_length=500)
    owner_role: str = Field(max_length=40)
    steps: list[StepInput] = Field(min_length=1, max_length=30)
    active: bool = True


class ProcessEdit(ProcessInput):
    version: int = Field(ge=1)


class RunInput(BaseModel):
    version: int = Field(ge=1)
    title: str = Field(min_length=3, max_length=120)
    start_on: date


class RunCancel(BaseModel):
    version: int = Field(ge=1)


def manager(user):
    return bool(effective_roles(user) & {'head', 'admin'})


def can_launch(user, p):
    return 'tasks.write' in permissions(user) and (manager(user) or p.owner_role in effective_roles(user))


def schedule(steps, start):
    """Deadline day of each step: the steps go one after another, each takes its days."""
    day, days = start, []
    for s in steps:
        day = date.fromordinal(day.toordinal()+s['days'])
        days.append(day)
    return days


def ref(run_id, key):
    return f'{run_id}:{key}'


def result_basis(task):
    return {key: getattr(task, key) for key in ('id', 'title', 'role', 'assignee_id', 'source', 'object_ref')}


def result_current(step, task):
    history = step.get('result_history') or []
    result = history[-1] if history else None
    return bool(result and task and history_valid(history) and result.get('task_basis') == result_basis(task))


def run_view(run, tasks, process_title=None, user=None, process=None, employees=None, eligible_ids=None):
    steps, done, current = [], 0, None
    for i, s in enumerate(run.steps):
        t = tasks.get(s.get('task_id'))
        state = t.status if t else 'missing'
        required = s.get('result_required', False)
        history = s.get('result_history') or []
        result = history[-1] if history else None
        actual = result_current(s, t)
        result_state = 'not_required' if not required else 'missing' if not result else 'stale' if not actual else result['outcome']
        complete = state == 'done' and (not required or result_state == 'confirmed')
        if complete: done += 1
        elif current is None and state != 'cancelled': current = i
        person = (employees or {}).get(t.assignee_id) if t else None
        can_record = bool(user and process and t and person and person.active and t.role in person.roles and person.subject
            and person.id in (eligible_ids or set())
            and 'tasks.write' in permissions(user) and (manager(user) or s.get('owner_role_snapshot', process.owner_role) in effective_roles(user) or t.role in effective_roles(user) and person.subject == user['id']))
        reveal = user is None or bool(process and (manager(user) or 'viewer' in effective_roles(user) or t and t.role in effective_roles(user) or s.get('owner_role_snapshot', process.owner_role) in effective_roles(user)))
        steps.append({'key': s['key'], 'title': s['title'], 'role': s['role'], 'role_name': ROLES.get(s['role'], s['role']), 'due_on': s['due_on'],
                      'task_id': s.get('task_id'), 'task_version': t.version if t else None, 'status': state, 'status_name': STATUS.get(state, 'Задача удалена'),
                      'result_required': required, 'result_label': s.get('result_label') or 'Документированный результат',
                      'result_state': result_state, 'result': public_result(result) if reveal else None, 'result_history': [public_result(r) for r in history] if reveal else [],
                      'can_record_result': can_record and not run.cancelled and state != 'cancelled',
                      'responsible_name': person.name if person else None,
                      'late': state in ACTIVE and s['due_on'] < today().isoformat()})
    state = 'cancelled' if run.cancelled else 'done' if done == len(steps) else 'running'
    return {'id': run.id, 'version': run.version, 'title': run.title, 'started_on': run.started_on.isoformat(), 'state': state,
            'done': done, 'total': len(steps), 'current': current, 'late': any(s['late'] for s in steps), 'steps': steps,
            **({'process_title': process_title} if process_title else {})}


def documents(db, tenant):
    """Knowledge base documents a step can point to: code → current title, archived ones left out."""
    rows = list(db.scalars(select(Doc).where(Doc.tenant_id == tenant, Doc.archived.is_(False))))
    titles = {v.id: v.title for v in db.scalars(select(DocVersion).where(DocVersion.tenant_id == tenant, DocVersion.id.in_([d.current_version_id for d in rows if d.current_version_id])))} if rows else {}
    return {d.code: titles[d.current_version_id] for d in rows if d.current_version_id in titles}


def listing(db, user):
    tenant = user['tenant_id']
    docs = documents(db, tenant)
    processes = list(db.scalars(select(Process).where(Process.tenant_id == tenant).order_by(Process.active.desc(), Process.title)))
    runs = list(db.scalars(select(Run).where(Run.tenant_id == tenant).order_by(Run.started_on.desc(), Run.created_at.desc())))
    ids = [s.get('task_id') for r in runs for s in r.steps if s.get('task_id')]
    tasks = {t.id: t for t in db.scalars(select(Task).where(Task.tenant_id == tenant, Task.id.in_(ids)))} if ids else {}
    people = {e.id: e for e in db.scalars(select(Employee).where(Employee.tenant_id == tenant))}
    from .team_assignment import eligible
    eligible_ids = {e.id for e in eligible(db, tenant)}
    process_by_id = {p.id: p for p in processes}
    by_process = {}
    for r in runs: by_process.setdefault(r.process_id, []).append(run_view(r, tasks, user=user, process=process_by_id.get(r.process_id), employees=people, eligible_ids=eligible_ids))
    items = []
    for p in processes:
        views = by_process.get(p.id, [])
        running = [v for v in views if v['state'] == 'running']
        items.append({'id': p.id, 'version': p.version, 'title': p.title, 'purpose': p.purpose, 'trigger': p.trigger, 'active': p.active,
                      'owner_role': p.owner_role, 'owner_name': ROLES.get(p.owner_role, p.owner_role),
                      'steps': [{**s, 'role_name': ROLES.get(s['role'], s['role']), 'doc_title': docs.get(s.get('doc') or '')} for s in p.steps],
                      'days': sum(s['days'] for s in p.steps), 'roles': sorted({ROLES.get(s['role'], s['role']) for s in p.steps}),
                      'running': running, 'finished': [v for v in views if v['state'] != 'running'][:5], 'launched': len(views),
                      'can_launch': p.active and can_launch(user, p)})
    return {'items': items, 'roles': ROLES, 'docs': [{'code': k, 'title': v} for k, v in sorted(docs.items(), key=lambda x: x[1].casefold())],
            'today': today().isoformat(), 'can': {'write': 'team.write' in permissions(user)}}


def check(db, user, body):
    roles = {body.owner_role, *(s.role for s in body.steps)}
    if roles-set(ROLES): raise HTTPException(422, 'Неверная роль')
    if any(s.result_required and s.role == 'viewer' for s in body.steps): raise HTTPException(422, 'Для подтверждения результата выберите рабочую роль')
    if len({s.key for s in body.steps}) != len(body.steps): raise HTTPException(422, 'Шаги повторяются')
    if len(body.title.strip()) < 3 or any(len(s.title.strip()) < 2 for s in body.steps): raise HTTPException(422, 'Заполните названия процесса и шагов')
    wanted = {s.doc for s in body.steps if s.doc}
    if wanted-set(documents(db, user['tenant_id'])): raise HTTPException(422, 'Инструкция не найдена в базе знаний или в архиве')


def fields(body):
    return {'title': body.title.strip(), 'purpose': body.purpose.strip(), 'trigger': body.trigger.strip(), 'owner_role': body.owner_role, 'active': body.active,
            'steps': [{'key': s.key, 'title': s.title.strip(), 'role': s.role, 'days': s.days, 'note': s.note.strip(),
                       'checklist': [c.strip() for c in s.checklist if c.strip()], 'result_required': s.result_required,
                       'result_label': s.result_label.strip(), **({'doc': s.doc} if s.doc else {})} for s in body.steps]}


def create(db, user, body):
    check(db, user, body)
    p = Process(tenant_id=user['tenant_id'], author=user['id'], **fields(body))
    db.add(p); db.flush()
    log(db, user, 'process.created', {'id': p.id, 'title': p.title, 'steps': len(p.steps)})
    return p


def owned(db, user, model, identity, what):
    row = db.scalar(select(model).where(model.tenant_id == user['tenant_id'], model.id == identity).with_for_update())
    if not row: raise HTTPException(404, what+' не найден')
    return row


def edit(db, user, process_id, body):
    p = owned(db, user, Process, process_id, 'Процесс')
    check(db, user, body)
    if p.version != body.version: raise HTTPException(409, 'Процесс изменился. Обновите страницу')
    before = {'title': p.title, 'steps': [s['title'] for s in p.steps], 'active': p.active}
    for k, v in fields(body).items(): setattr(p, k, v)
    p.version += 1
    log(db, user, 'process.updated', {'id': p.id, 'before': before, 'after': {'title': p.title, 'steps': [s['title'] for s in p.steps], 'active': p.active}})
    return p


def launch(db, user, process_id, body):
    p = owned(db, user, Process, process_id, 'Процесс')
    if not can_launch(user, p): raise HTTPException(403, 'Запускает руководитель или ответственный за процесс')
    if not p.active: raise HTTPException(422, 'Процесс выключен')
    if p.version != body.version: raise HTTPException(409, 'Процесс изменился. Обновите страницу')
    if abs((body.start_on-today()).days) > 365: raise HTTPException(422, 'Дата начала вне года от сегодня')
    title = body.title.strip()
    run = Run(tenant_id=user['tenant_id'], process_id=p.id, title=title, started_on=body.start_on, started_by=user['id'], steps=[])
    db.add(run); db.flush()
    steps = []
    for i, (s, day) in enumerate(zip(p.steps, schedule(p.steps, body.start_on))):
        task = Task(tenant_id=user['tenant_id'], title=f'{s["title"]} · {title}'[:200], role=s['role'], priority='normal', source=SOURCE,
                    object_ref=ref(run.id, s['key']), due_at=deadline(day, 0),
                    checklist=[{'key': f'step_{j+1}', 'label': label, 'done': False} for j, label in enumerate(s.get('checklist') or [])])
        db.add(task)
        record_created(db, task, mode='manual', source_kind='process.run', actor=user['id'])
        steps.append({'key': s['key'], 'title': s['title'], 'role': s['role'], 'note': s.get('note', ''), 'due_on': day.isoformat(), 'task_id': task.id, 'result_required': s.get('result_required', False),
                      'result_label': s.get('result_label', ''), 'result_history': [], 'owner_role_snapshot': p.owner_role, **({'doc': s['doc']} if s.get('doc') else {})})
    run.steps = steps
    log(db, user, 'process.launched', {'process_id': p.id, 'run_id': run.id, 'title': title, 'tasks': len(steps)})
    return run


def cancel(db, user, run_id, body):
    run = owned(db, user, Run, run_id, 'Запуск')
    p = db.scalar(select(Process).where(Process.tenant_id == user['tenant_id'], Process.id == run.process_id))
    if not p or not can_launch(user, p): raise HTTPException(403, 'Останавливает руководитель или ответственный за процесс')
    if run.version != body.version: raise HTTPException(409, 'Запуск изменился. Обновите страницу')
    if run.cancelled: raise HTTPException(422, 'Запуск уже остановлен')
    ids = [s['task_id'] for s in run.steps]
    stopped = 0
    for t in db.scalars(select(Task).where(Task.tenant_id == user['tenant_id'], Task.id.in_(ids), Task.status.in_(ACTIVE))):
        change_status(db, t, t.version, 'cancelled', mode='manual', source_kind='process.cancelled', actor=user['id']); stopped += 1
    run.cancelled = True; run.version += 1
    log(db, user, 'process.cancelled', {'run_id': run.id, 'title': run.title, 'tasks_cancelled': stopped})
    return run


def context(db, user, task):
    """Facts for a task set by a process: which process, which launch, which step and how the step before it stands."""
    run_id, _, key = (task.object_ref or '').partition(':')
    run = db.scalar(select(Run).where(Run.tenant_id == user['tenant_id'], Run.id == run_id))
    if not run: return [], None
    p = db.scalar(select(Process).where(Process.tenant_id == user['tenant_id'], Process.id == run.process_id))
    i = next((n for n, s in enumerate(run.steps) if s['key'] == key), None)
    if i is None: return [], None
    facts = [('Процесс', p.title if p else 'удалён'), ('Запуск', run.title), ('Шаг', f'{i+1} из {len(run.steps)}')]
    if i:
        prev = run.steps[i-1]
        before = db.scalar(select(Task.status).where(Task.tenant_id == user['tenant_id'], Task.id == prev['task_id']))
        facts.append(('Предыдущий шаг', f'{prev["title"]} — {STATUS.get(before, "задача удалена").lower()}'))
    doc = run.steps[i].get('doc')
    if doc:
        title = documents(db, user['tenant_id']).get(doc)
        facts.append(('Инструкция', f'«{title}» — Команда → База знаний' if title else 'документ в архиве или удалён'))
    note = run.steps[i].get('note') or ''
    return facts, note or None


class ResultInput(BaseModel):
    """A person's observed result, not a verified response from an external system."""
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1)
    task_version: int = Field(ge=1)
    idempotency_key: UUID
    outcome: str = Field(pattern=r'^(confirmed|needs_review|not_confirmed)$')
    source_ref: str = Field(min_length=3, max_length=1000)
    note: str = Field(min_length=3, max_length=2000)
    observed_on: date

    @field_validator('source_ref', 'note')
    @classmethod
    def meaningful(cls, value):
        value = value.strip()
        if len(value) < 3: raise ValueError('Укажите документ и содержательный результат')
        return value


def result_hash(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def history_valid(history):
    previous = None
    for i, record in enumerate(history, 1):
        if record.get('revision') != i or record.get('previous_hash') != previous: return False
        if record.get('fingerprint') != result_hash({k: v for k, v in record.items() if k != 'fingerprint'}): return False
        previous = record['fingerprint']
    return True


def public_result(record):
    if not record: return None
    return {key: record.get(key) for key in ('revision', 'outcome', 'source_ref', 'note', 'observed_on', 'recorded_at',
        'recorded_by', 'responsible_employee_id', 'responsible_name', 'basis', 'external_verified')}


def record_result(db, user, run_id, step_key, body):
    """Append a bounded result under team/run/task locks; the caller commits once."""
    from .team_assignment import lock_team
    lock_team(db, user['tenant_id'])
    if db.get_bind().dialect.name == 'sqlite':
        db.execute(text('UPDATE workspace_process_runs SET id=id WHERE 0=1'))
    run = owned(db, user, Run, run_id, 'Запуск')
    process = db.scalar(select(Process).where(Process.tenant_id == user['tenant_id'], Process.id == run.process_id))
    index = next((i for i, s in enumerate(run.steps) if s['key'] == step_key), None)
    if index is None: raise HTTPException(404, 'Шаг не найден')
    step = run.steps[index]
    task = db.scalar(select(Task).where(Task.tenant_id == user['tenant_id'], Task.id == step.get('task_id')))
    if not process or not task: raise HTTPException(404, 'Связанная задача недоступна')
    person = db.scalar(select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.id == task.assignee_id).with_for_update()) if task.assignee_id else None
    allowed = manager(user) or step.get('owner_role_snapshot', process.owner_role) in effective_roles(user) or bool(person and task.role in effective_roles(user) and person.subject == user['id'])
    if 'tasks.write' not in permissions(user) or not allowed: raise HTTPException(403, 'Результат фиксирует исполнитель или ответственный за процесс')
    if not person or not person.active or not person.subject or task.role not in person.roles:
        raise HTTPException(422, 'Сначала назначьте задачу активному сотруднику с личным входом и ролью шага')
    if person.subject.startswith('local:'):
        from ..local_account_models import LocalAccount
        account = db.scalar(select(LocalAccount).where(LocalAccount.tenant_id == user['tenant_id'], LocalAccount.id == person.subject[6:]).with_for_update())
        if not account or not account.active or not account.password_hash or task.role not in account.roles:
            raise HTTPException(422, 'Личный вход исполнителя ещё не активирован или не имеет роли шага')
    if not step.get('result_required'): raise HTTPException(422, 'Для этого запуска документированный результат не предусмотрен')
    request_hash = result_hash({'actor': user['id'], 'step_key': step_key, 'body': body.model_dump(mode='json')})
    for stored_step in run.steps:
        history = stored_step.get('result_history') or []
        if not history_valid(history): raise HTTPException(409, 'История результатов требует проверки целостности')
        for record in history:
            if record.get('idempotency_key') == str(body.idempotency_key):
                if record.get('request_hash') != request_hash: raise HTTPException(409, 'Ключ результата уже использован с другими данными')
                return {'id': run.id, 'version': run.version, 'result': public_result(record), 'unchanged': True}
    if run.cancelled or task.status == 'cancelled': raise HTTPException(422, 'Остановленный шаг не подтверждается как выполненный')
    if body.observed_on < date(2000, 1, 1) or body.observed_on > today(): raise HTTPException(422, 'Дата результата должна быть прошедшей или сегодняшней')
    claimed = db.execute(update(Run).where(Run.id == run.id, Run.tenant_id == user['tenant_id'], Run.version == body.version)
        .values(version=Run.version+1), execution_options={'synchronize_session': False})
    if claimed.rowcount != 1: raise HTTPException(409, 'Запуск изменился. Введённый результат сохраните и сверьте актуальную версию')
    claimed_task = db.execute(update(Task).where(Task.id == task.id, Task.tenant_id == user['tenant_id'], Task.version == body.task_version)
        .values(version=Task.version, updated_at=Task.updated_at), execution_options={'synchronize_session': False})
    if claimed_task.rowcount != 1: raise HTTPException(409, 'Задача изменилась. Проверьте назначение и состояние перед подтверждением')
    db.refresh(task)
    if task.assignee_id != person.id or task.role not in person.roles: raise HTTPException(409, 'Исполнитель задачи изменился')
    history = step.get('result_history') or []
    if len(history) >= 20: raise HTTPException(422, 'Достигнут предел истории результата этого шага')
    result = {'revision': len(history)+1, 'outcome': body.outcome, 'source_ref': body.source_ref, 'note': body.note,
        'observed_on': body.observed_on.isoformat(), 'recorded_at': now().isoformat(), 'recorded_by': user['id'],
        'responsible_employee_id': person.id, 'responsible_name': person.name, 'task_basis': result_basis(task),
        'basis': 'manual_attestation', 'external_verified': False, 'idempotency_key': str(body.idempotency_key),
        'request_hash': request_hash, 'previous_hash': history[-1]['fingerprint'] if history else None}
    result['fingerprint'] = result_hash(result)
    steps = [dict(s) for s in run.steps]
    steps[index] = {**step, 'result_history': [*history, result]}
    if len(json.dumps(steps, ensure_ascii=False).encode()) > 2*1024*1024: raise HTTPException(422, 'История запуска превышает допустимый размер')
    run.steps = steps
    db.refresh(run, ['version'])
    log(db, user, 'process.result_recorded', {'run_id': run.id, 'step_key': step_key, 'task_id': task.id,
        'revision': result['revision'], 'outcome': body.outcome, 'fingerprint': result['fingerprint'], 'external_verified': False})
    return {'id': run.id, 'version': run.version, 'result': public_result(result), 'unchanged': False}
