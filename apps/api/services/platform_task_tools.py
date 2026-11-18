"""Task automation projections over the existing domain services."""
from ..security import effective_roles
from .role_policies import bases_for_codes
from copy import deepcopy
from types import SimpleNamespace
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import Audit, Task, now
from ..security import permissions, ROLES
from ..workspace_v2_models import WorkspaceSignalRule as Rule, WorkspaceTaskTemplate as Template
from ..domains import task_types
from . import task_rules_v2, workspace_signals as signals
from .audit import log
from .operations import claim


def rules(db, user):
    report = task_rules_v2.report(db, user)
    saved = {r.code: r for r in db.scalars(select(Rule).where(Rule.tenant_id == user['tenant_id']))}
    people, _ = signals.owners(db, user['tenant_id'])
    return {'items': [{**item, 'version': saved[item['code']].version if item['code'] in saved else 0,
        'config': {**signals.CATALOG[item['code']]['config'], **(saved[item['code']].config if item['code'] in saved else {})},
        'assignee_id': saved[item['code']].assignee_id if item['code'] in saved else None} for item in report['items']],
        'people': [{'value': p.id, 'label': p.name, 'roles': sorted(bases_for_codes(db, user['tenant_id'], p.roles))} for p in people],
        'can_configure': 'automation.write' in permissions(user)}


def trial(db, user, body):
    """Simulate the real evaluator in a rolled-back savepoint, including debounce,
    grouping, cooldowns, assignment and SLA. No commit, audit or task survives.
    The detached rule also keeps saved observations and last_run_at untouched.
    """
    from ..services.task_access import assignee
    definition = signals.CATALOG[body.code]
    config = signals.validated_config(body.code, body.config)
    saved = db.scalar(select(Rule).where(Rule.tenant_id == user['tenant_id'], Rule.code == body.code))
    if (saved.version if saved else 0) != body.version: raise HTTPException(409, 'Правило изменилось; обновите страницу')
    chosen = body.assignee_id if 'assignee_id' in body.model_fields_set else saved.assignee_id if saved else None
    if chosen: assignee(db, chosen, definition['role'], user['tenant_id'])
    # All evaluation side effects are confined to a savepoint and rolled back.
    rule = SimpleNamespace(tenant_id=user['tenant_id'], code=body.code, mode=body.mode,
        config=config, assignee_id=chosen,
        observations=deepcopy(saved.observations or {}) if saved and saved.mode==body.mode and saved.config==config and saved.assignee_id==chosen else {})
    def frozen(t):
        return {'id':t.id,'ref':t.object_ref,'title':t.title,'status':t.status,'priority':t.priority,'role':t.role,'assignee_id':t.assignee_id,'due_at':t.due_at,'grouped_into':(t.sla_snapshot or {}).get('grouped_into')}
    before = {t.id:frozen(t) for t in db.scalars(select(Task).where(Task.tenant_id == user['tenant_id'],Task.source==signals.source_of(body.code)))}
    savepoint = db.begin_nested()
    try:
        if body.mode == 'observe': rule.mode = 'active'
        result = signals.run(db, rule)
        db.flush()
        changes = []
        items = []
        for task in db.scalars(select(Task).where(Task.tenant_id==user['tenant_id'],Task.source==signals.source_of(body.code))):
            after = frozen(task)
            old = before.get(task.id)
            if old is None:
                items.append({k:after[k] for k in ('ref','title','priority','role','assignee_id','due_at')})
                changes.append({'action':'create','title':task.title,'task_id':None,'before':None,'after':after})
                continue
            if old == after: continue
            if old['status'] != after['status']:
                action = 'merge' if after['grouped_into'] else 'close'
                changes.append({'action':action,'title':task.title,'task_id':task.id,'before':old,'after':after})
            if old['assignee_id'] != after['assignee_id']:
                changes.append({'action':'assign','title':task.title,'task_id':task.id,'before':old,'after':after})
            if old['priority'] != after['priority']:
                changes.append({'action':'raise','title':task.title,'task_id':task.id,'before':old,'after':after})
            if old['title'] != after['title']:
                changes.append({'action':'update','title':task.title,'task_id':task.id,'before':old,'after':after})
        return {'items':items,'changes':changes,'result':result,'signals':result['signals'],
                'held':result['held'],'mode':body.mode,'projected':body.mode=='observe','external_requests':0}

    finally:
        savepoint.rollback()


def templates(db, user):
    saved = {t.code: t for t in db.scalars(select(Template).where(Template.tenant_id == user['tenant_id']))}
    manager = bool(effective_roles(user) & {'head', 'admin'})
    from .sla import workday_minutes
    minutes = workday_minutes(db,user['tenant_id'])
    return {'items': [template(s, saved.get(code), user, manager, minutes) for code,s in task_types.CATALOG.items() if task_types.visible(user,s)],
            'can_edit': 'team.write' in permissions(user)}


def template(spec, saved, user, manager, minutes=540):
    return {'code':spec['code'], 'title':saved.title if saved else spec['title'], 'role':spec['role'],
        'role_name':ROLES.get(spec['role'],spec['role']), 'steps':saved.checklist if saved else [r['label'] for r in spec['checklist']],
        'business_minutes':saved.business_minutes if saved else max(1, spec['calendar_sla_minutes']//1440)*minutes, 'minutes_per_day':minutes,
        'version':saved.version if saved else 0, 'can_create':'tasks.write' in permissions(user) and (manager or spec['role'] in effective_roles(user))}


def save_template(db, user, code, body):
    if code not in task_types.CATALOG: raise HTTPException(404, 'Шаблон не найден')
    row = db.scalar(select(Template).where(Template.tenant_id == user['tenant_id'], Template.code == code).with_for_update())
    if (row.version if row else 0) != body.version: raise HTTPException(409, 'Шаблон изменился; обновите страницу')
    if row: claim(db, row, body.version)
    else:
        row = Template(tenant_id=user['tenant_id'], code=code);db.add(row)
    row.title, row.checklist, row.business_minutes = body.title, body.steps, body.business_minutes
    try: db.flush()
    except IntegrityError:
        db.rollback();raise HTTPException(409, 'Шаблон уже изменён')
    log(db, user, 'task_template.updated', {'code':code,'version':row.version,'title':row.title,'steps':row.checklist,'business_minutes':row.business_minutes})
    db.commit()
    from .sla import workday_minutes
    return template(task_types.CATALOG[code], row, user, True, workday_minutes(db,user['tenant_id']))


def create_from_template(db, user, code, body):
    spec = task_types.CATALOG.get(code)
    if spec is None: raise HTTPException(404, 'Шаблон не найден')
    row = db.scalar(select(Template).where(Template.tenant_id == user['tenant_id'],Template.code == code).with_for_update())
    if (row.version if row else 0) != body.version: raise HTTPException(409, 'Шаблон изменился; обновите страницу')
    # Use the original writer to enforce role, assignee and manual task lifecycle.
    from .sla import workday_minutes
    minutes = body.business_minutes or (row.business_minutes if row else max(1,spec['calendar_sla_minutes']//1440)*workday_minutes(db,user['tenant_id']))
    original = task_types.Create(title=body.title or (row.title if row else spec['title']), assignee_id=body.assignee_id,
        business_minutes=minutes if body.due_minutes is None else None, due_minutes=body.due_minutes)
    # The legacy writer commits; patch its frozen checklist in the same transaction
    # by using its supported snapshot override, never a second write after commit.
    return task_types.create_from_spec(code, original, user, db, template_steps=row.checklist if row else None)
