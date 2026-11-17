"""Company task types: name, default role/priority/due, checklist template, stages."""
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from ..automation_models import CompanyTaskType
from ..security import ROLES, permissions
from .audit import log

CONFIGURE = 'automation.write'


def clean_list(items, limit, size, what):
    cleaned = list(dict.fromkeys(i.strip() for i in items or [] if i and i.strip()))
    if len(cleaned) > limit or any(len(i) > size for i in cleaned):
        raise HTTPException(422, f'{what}: не больше {limit} пунктов по {size} символов')
    return cleaned


def type_dict(row):
    return {'code': row.code, 'name': row.name, 'role': row.role, 'priority': row.priority, 'due_days': row.due_days,
            'checklist': row.checklist, 'stages': row.stages, 'active': row.active, 'version': row.version, 'custom': True}


def catalog(db, user, include_inactive=False):
    query = select(CompanyTaskType).where(CompanyTaskType.tenant_id == user['tenant_id'])
    if not include_inactive: query = query.where(CompanyTaskType.active.is_(True))
    return {'items': [type_dict(r) for r in db.scalars(query.order_by(CompanyTaskType.name))],
            'can_configure': CONFIGURE in permissions(user), 'roles': [{'id': k, 'label': v} for k, v in ROLES.items()]}


def owned(db, tenant, code, lock=False):
    query = select(CompanyTaskType).where(CompanyTaskType.tenant_id == tenant, CompanyTaskType.code == code)
    return db.scalar(query.with_for_update() if lock else query)


def validate(body):
    if body.role is not None and body.role not in ROLES: raise HTTPException(422, 'Неизвестная роль')


def create(db, user, body):
    if CONFIGURE not in permissions(user): raise HTTPException(403, 'Типы задач настраивает руководитель или администратор')
    validate(body)
    names = {r.name.casefold() for r in db.scalars(select(CompanyTaskType).where(CompanyTaskType.tenant_id == user['tenant_id'],
             CompanyTaskType.active.is_(True)))}
    if body.name.casefold() in names: raise HTTPException(422, 'Тип с таким названием уже есть')
    if len(names) >= 100: raise HTTPException(422, 'Не больше 100 типов задач')
    row = CompanyTaskType(tenant_id=user['tenant_id'], code='c_' + uuid4().hex[:10], name=body.name, role=body.role,
                          priority=body.priority, due_days=body.due_days, checklist=clean_list(body.checklist, 30, 200, 'Чек-лист'),
                          stages=clean_list(body.stages, 12, 60, 'Этапы'), active=True, version=1, created_by=user['id'])
    db.add(row); db.flush()
    log(db, user, 'task_type.created', type_dict(row))
    return type_dict(row)


def update(db, user, code, body):
    if CONFIGURE not in permissions(user): raise HTTPException(403, 'Типы задач настраивает руководитель или администратор')
    validate(body)
    row = owned(db, user['tenant_id'], code, lock=True)
    if row is None: raise HTTPException(404, 'Тип задачи не найден')
    if row.version != body.version: raise HTTPException(409, 'Тип задачи изменился. Обновите страницу')
    before = type_dict(row)
    for name in ('name', 'role', 'priority', 'active'):
        if getattr(body, name) is not None: setattr(row, name, getattr(body, name))
    if 'due_days' in body.model_fields_set: row.due_days = body.due_days
    if body.checklist is not None: row.checklist = clean_list(body.checklist, 30, 200, 'Чек-лист')
    if body.stages is not None: row.stages = clean_list(body.stages, 12, 60, 'Этапы')
    row.version += 1
    log(db, user, 'task_type.updated', {'before': before, 'after': type_dict(row)})
    return type_dict(row)


def defaults(db, tenant, code):
    """What a new task of this type starts with (None when the code is not a company type)."""
    if not code or not code.startswith('c_'): return None
    row = owned(db, tenant, code)
    if row is None or not row.active: raise HTTPException(422, 'Тип задачи недоступен')
    return row


def set_stage(db, user, task, stage):
    row = defaults(db, user['tenant_id'], task.type_code) if task.type_code else None
    if row is None: raise HTTPException(422, 'У задачи нет своего типа с этапами')
    if stage is not None and stage not in row.stages: raise HTTPException(422, 'Такого этапа нет у типа задачи')
    before, task.stage = task.stage, stage
    task.version += 1
    log(db, user, 'task.stage_changed', {'id': task.id, 'type_code': task.type_code, 'from': before, 'to': stage})
