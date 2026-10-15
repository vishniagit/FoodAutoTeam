"""Team processes: how a piece of work is done, step by step, each step with a
responsible role and the days it takes. Launching a process sets one task per
step with deadlines one after another; the screen follows each launch by the
state of those tasks."""
from datetime import date
from typing import Annotated
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from ..models import Task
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
    return bool(set(user['roles']) & {'head', 'admin'})


def can_launch(user, p):
    return 'tasks.write' in permissions(user) and (manager(user) or p.owner_role in user['roles'])


def schedule(steps, start):
    """Deadline day of each step: the steps go one after another, each takes its days."""
    day, days = start, []
    for s in steps:
        day = date.fromordinal(day.toordinal()+s['days'])
        days.append(day)
    return days


def ref(run_id, key):
    return f'{run_id}:{key}'


def run_view(run, tasks, process_title=None):
    steps, done, current = [], 0, None
    for i, s in enumerate(run.steps):
        t = tasks.get(s.get('task_id'))
        state = t.status if t else 'missing'
        if state in ('done', 'cancelled'): done += 1
        elif current is None and state in ACTIVE: current = i
        steps.append({'key': s['key'], 'title': s['title'], 'role': s['role'], 'role_name': ROLES.get(s['role'], s['role']), 'due_on': s['due_on'],
                      'task_id': s.get('task_id'), 'status': state, 'status_name': STATUS.get(state, 'Задача удалена'),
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
    by_process = {}
    for r in runs: by_process.setdefault(r.process_id, []).append(run_view(r, tasks))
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
    if len({s.key for s in body.steps}) != len(body.steps): raise HTTPException(422, 'Шаги повторяются')
    if len(body.title.strip()) < 3 or any(len(s.title.strip()) < 2 for s in body.steps): raise HTTPException(422, 'Заполните названия процесса и шагов')
    wanted = {s.doc for s in body.steps if s.doc}
    if wanted-set(documents(db, user['tenant_id'])): raise HTTPException(422, 'Инструкция не найдена в базе знаний или в архиве')


def fields(body):
    return {'title': body.title.strip(), 'purpose': body.purpose.strip(), 'trigger': body.trigger.strip(), 'owner_role': body.owner_role, 'active': body.active,
            'steps': [{'key': s.key, 'title': s.title.strip(), 'role': s.role, 'days': s.days, 'note': s.note.strip(),
                       'checklist': [c.strip() for c in s.checklist if c.strip()], **({'doc': s.doc} if s.doc else {})} for s in body.steps]}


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
        steps.append({'key': s['key'], 'title': s['title'], 'role': s['role'], 'note': s.get('note', ''), 'due_on': day.isoformat(), 'task_id': task.id, **({'doc': s['doc']} if s.get('doc') else {})})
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
