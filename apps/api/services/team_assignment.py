"""Assign role queues to actual team members without replacing existing owners."""
from hashlib import sha256
from sqlalchemy import select, func, text
from ..local_account_models import LocalAccount
from ..models import Task
from ..workspace_models import Employee
from .audit import log


def lock_team(db, tenant):
    # Membership edits, password activation and automatic assignment use the
    # same lock order: tenant -> employee -> task. No identity is logged here.
    if db.bind.dialect.name == 'postgresql':
        key = int.from_bytes(sha256(('team:' + tenant).encode()).digest()[:8], 'big', signed=True)
        db.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': key})


def eligible(db, tenant, *, lock=False):
    query = select(Employee).where(Employee.tenant_id == tenant, Employee.active.is_(True),
                                  Employee.subject.is_not(None)).order_by(Employee.id)
    people = list(db.scalars(query.with_for_update() if lock else query))
    local = {('local:' + row.id): row for row in db.scalars(select(LocalAccount).where(
        LocalAccount.tenant_id == tenant, LocalAccount.active.is_(True), LocalAccount.password_hash.is_not(None)))}
    return [p for p in people if p.subject and (not p.subject.startswith('local:') or p.subject in local)]


def owners(db, tenant):
    people = eligible(db, tenant)
    loads = dict(db.execute(select(Task.assignee_id, func.count(Task.id)).where(Task.tenant_id == tenant,
        Task.assignee_id.is_not(None), Task.status.not_in(('done', 'cancelled'))).group_by(Task.assignee_id)).all()) if people else {}
    return people, loads


def pick(people, loads, role, role_bases=None):
    fit = [p for p in people if role in {((role_bases or {}).get(code, code)) for code in (p.roles or [])}]
    if not fit: return None
    person = min(fit, key=lambda p: (loads.get(p.id, 0), p.name, p.id))
    loads[person.id] = loads.get(person.id, 0) + 1
    return person.id


def assign_open(db, user, *, exclude=()):
    tenant = user['tenant_id']; lock_team(db, tenant)
    people = [person for person in eligible(db, tenant, lock=True) if person.id not in exclude]
    loads = dict(db.execute(select(Task.assignee_id, func.count(Task.id)).where(Task.tenant_id == tenant,
        Task.assignee_id.is_not(None), Task.status.not_in(('done', 'cancelled'))).group_by(Task.assignee_id)).all())
    assigned = 0
    from .role_policies import stored
    role_bases = {code: row['base_role'] for code, row in stored(db, tenant).items() if not row['archived']}
    roles = {role_bases.get(role, role) for p in people for role in p.roles}
    if roles:
        tasks = db.scalars(select(Task).where(Task.tenant_id == tenant, Task.assignee_id.is_(None),
            Task.status.not_in(('done', 'cancelled')), Task.role.in_(roles)).order_by(Task.due_at, Task.id).with_for_update())
        for task in tasks:
            person = pick(people, loads, task.role, role_bases)
            if person is None: continue
            task.assignee_id = person; task.version += 1; assigned += 1
            from .personal_notifications import assigned as notify
            notify(db,task)
            log(db, user, 'task.assigned', {'id': task.id, 'before': None, 'after': person, 'basis': 'team_roles'})
    return assigned
