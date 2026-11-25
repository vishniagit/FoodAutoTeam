"""Saved views of registries and custom fields (release 9).

Views: a named registry state, personal (only its owner) or shared with the team
(configured by head/admin). Custom fields: definitions per entity and values per
object, each value versioned and audited. Reading a value needs the same right as
reading the object; payroll-private expenses stay invisible.
"""
import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from math import isfinite
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy import Float, Text, cast, false, func, select
from sqlalchemy.dialects.postgresql import array

from ..custom_models import CustomField, CustomFieldValue, SavedView
from ..security import permissions
from .audit import log

CONFIGURE = 'automation.write'
REGISTRIES = {'products': 'catalog.read', 'tasks': 'tasks.read', 'expenses': 'finance.read', 'suppliers': 'suppliers.read',
# Supply views follow the stock screen (catalog.read); replenishment data stays guarded by its own API.
              'supply': 'catalog.read', 'feedback': 'catalog.read', 'sales': 'catalog.read', 'finance': 'finance.read'}
ENTITIES = {'product': ('catalog.read', 'catalog.write'), 'task': ('tasks.read', 'tasks.write'),
            'supplier': ('suppliers.read', 'suppliers.write'), 'expense': ('finance.read', 'finance.write')}
TYPES = ('text', 'number', 'date', 'select', 'url', 'bool')
STATE_BYTES = 20000
MAX_FIELDS = 50


class ValueFilter(BaseModel):
    key: str = Field(max_length=40)
    op: Literal['eq', 'empty', 'filled', 'range']
    value: str = Field('', max_length=500)
    from_: str = Field('', alias='from', max_length=500)
    to: str = Field('', max_length=500)


def parse_value_filters(raw):
    try:
        return TypeAdapter(list[ValueFilter]).validate_json(raw)
    except ValidationError:
        raise HTTPException(422, 'Некорректные фильтры дополнительных полей') from None


def value_filters(db, user, entity, object_id, filters):
    if not filters:
        return []
    if len(filters) > MAX_FIELDS:
        raise HTTPException(422, 'Слишком много фильтров дополнительных полей')
    entity_access(user, entity)
    tenant = user['tenant_id']
    fields = {row.key: row for row in db.scalars(select(CustomField).where(
        CustomField.tenant_id == tenant, CustomField.entity == entity, CustomField.active.is_(True),
        CustomField.key.in_([item.key for item in filters])))}

    def number(value):
        try:
            result = float(value.strip().replace(',', '.'))
        except ValueError:
            return None
        return result if isfinite(result) else None

    conditions = []
    sqlite = db.get_bind().dialect.name == 'sqlite'
    cell = (func.json_extract(CustomFieldValue.value, '$') if sqlite else
            CustomFieldValue.value.op('#>>', return_type=Text)(array([], type_=Text)))
    for item in filters:
        field = fields.get(item.key)
        if field is None or (item.op == 'eq' and not item.value):
            continue
        value = select(CustomFieldValue.id).where(CustomFieldValue.tenant_id == tenant,
            CustomFieldValue.entity == entity, CustomFieldValue.field_id == field.id,
            CustomFieldValue.object_id == object_id, cell.is_not(None), cell != '')
        if item.op == 'empty':
            conditions.append(~value.exists())
            continue
        comparable = cast(cell, Float) if field.type == 'number' else cell
        def bound(raw):
            return number(raw) if field.type == 'number' else raw

        if item.op == 'eq':
            if field.type == 'bool':
                expected = int(item.value == 'true') if sqlite else item.value
                predicate = cell == expected if item.value in ('true', 'false') else false()
            else:
                expected = bound(item.value)
                predicate = comparable == expected if expected is not None else false()
            value = value.where(predicate)
        elif item.op == 'range':
            if item.from_:
                lower = bound(item.from_)
                value = value.where(comparable >= lower if lower is not None else false())
            if item.to:
                upper = bound(item.to)
                value = value.where(comparable <= upper if upper is not None else false())
        conditions.append(value.exists())
    return conditions


def need(user, permission):
    if permission not in permissions(user):
        raise HTTPException(403, 'Недостаточно прав')


def check_version(row, version):
    if version != row.version:
        raise HTTPException(409, 'Объект изменился. Обновите страницу')
    row.version += 1


# ---------- saved views ----------

def view_dict(row, user):
    return {'id': row.id, 'registry': row.kind, 'name': row.name, 'shared': row.shared, 'state': row.state,
            'position': row.position, 'version': row.version, 'mine': row.owner_id == user['id'],
            'can_edit': can_edit_view(row, user), 'updated_at': row.updated_at}


def can_edit_view(row, user):
    return CONFIGURE in permissions(user) if row.shared else row.owner_id == user['id']


def registry_access(user, registry):
    if registry not in REGISTRIES:
        raise HTTPException(422, 'Неизвестный реестр')
    need(user, REGISTRIES[registry])


def valid_state(state):
    if len(json.dumps(state, ensure_ascii=False, default=str)) > STATE_BYTES:
        raise HTTPException(422, 'Представление слишком большое')
    return state


def views(db, user, registry):
    registry_access(user, registry)
    rows = db.scalars(select(SavedView).where(SavedView.tenant_id == user['tenant_id'], SavedView.kind == registry)
                      .order_by(SavedView.shared.desc(), SavedView.position, SavedView.created_at))
    return {'items': [view_dict(r, user) for r in rows if r.shared or r.owner_id == user['id']]}


def owned_view(db, user, identity):
    row = db.scalar(select(SavedView).where(SavedView.tenant_id == user['tenant_id'], SavedView.id == identity).with_for_update())
    if row is None or not (row.shared or row.owner_id == user['id']):
        raise HTTPException(404, 'Представление не найдено')
    registry_access(user, row.kind)
    return row


def create_view(db, user, body):
    registry_access(user, body.registry)
    if body.shared: need(user, CONFIGURE)
    count = len(views(db, user, body.registry)['items'])
    if count >= 50: raise HTTPException(422, 'Не больше 50 представлений в реестре')
    row = SavedView(tenant_id=user['tenant_id'], kind=body.registry, name=body.name, owner_id=user['id'],
                    shared=body.shared, state=valid_state(body.state), position=count, version=1)
    db.add(row); db.flush()
    log(db, user, 'view.created', {'id': row.id, 'registry': row.kind, 'name': row.name, 'shared': row.shared})
    return view_dict(row, user)


def update_view(db, user, identity, body):
    row = owned_view(db, user, identity)
    if not can_edit_view(row, user): raise HTTPException(403, 'Общее представление меняет руководитель или администратор')
    check_version(row, body.version)
    if body.shared is not None and body.shared != row.shared:
        need(user, CONFIGURE); row.shared = body.shared
    if body.name is not None: row.name = body.name
    if body.state is not None: row.state = valid_state(body.state)
    if body.position is not None: row.position = body.position
    log(db, user, 'view.updated', {'id': row.id, 'name': row.name, 'shared': row.shared, 'version': row.version})
    return view_dict(row, user)


def delete_view(db, user, identity, version):
    row = owned_view(db, user, identity)
    if not can_edit_view(row, user): raise HTTPException(403, 'Общее представление удаляет руководитель или администратор')
    if version != row.version: raise HTTPException(409, 'Объект изменился. Обновите страницу')
    log(db, user, 'view.deleted', {'id': row.id, 'name': row.name, 'registry': row.kind})
    db.delete(row)
    return {'id': identity, 'deleted': True}


# ---------- custom fields ----------

def entity_access(user, entity, write=False):
    if entity not in ENTITIES:
        raise HTTPException(422, 'Неизвестный тип объекта')
    need(user, ENTITIES[entity][1 if write else 0])


def field_dict(row):
    return {'id': row.id, 'entity': row.entity, 'key': row.key, 'label': row.label, 'type': row.type, 'options': row.options,
            'required': row.required, 'position': row.position, 'active': row.active, 'version': row.version, 'scope': row.scope}


def fields(db, user, entity, include_inactive=False):
    entity_access(user, entity)
    query = select(CustomField).where(CustomField.tenant_id == user['tenant_id'], CustomField.entity == entity)
    if not (include_inactive and CONFIGURE in permissions(user)): query = query.where(CustomField.active.is_(True))
    return {'items': [field_dict(r) for r in db.scalars(query.order_by(CustomField.position, CustomField.created_at))],
            'can_configure': CONFIGURE in permissions(user)}


def clean_options(type_, options):
    if type_ != 'select':
        return []
    cleaned = list(dict.fromkeys(o.strip() for o in options or [] if o and o.strip()))
    if not cleaned: raise HTTPException(422, 'Для списка нужны варианты')
    if len(cleaned) > 50 or any(len(o) > 80 for o in cleaned): raise HTTPException(422, 'Не больше 50 вариантов по 80 символов')
    return cleaned


def create_field(db, user, body):
    need(user, CONFIGURE); entity_access(user, body.entity)
    existing = list(db.scalars(select(CustomField).where(CustomField.tenant_id == user['tenant_id'], CustomField.entity == body.entity)))
    if len(existing) >= MAX_FIELDS: raise HTTPException(422, f'Не больше {MAX_FIELDS} полей')
    if any(f.label.casefold() == body.label.casefold() and f.active for f in existing):
        raise HTTPException(422, 'Поле с таким названием уже есть')
    scope = getattr(body, 'scope', None)
    if scope is not None:
        if body.entity != 'task': raise HTTPException(422, 'Область поля задаётся только для задач')
        from .company_task_types import defaults
        defaults(db, user['tenant_id'], scope)
    row = CustomField(tenant_id=user['tenant_id'], entity=body.entity, key='f' + uuid4().hex[:10], label=body.label, type=body.type, scope=scope,
                      options=clean_options(body.type, body.options), required=body.required, position=len(existing),
                      active=True, version=1, created_by=user['id'])
    db.add(row); db.flush()
    log(db, user, 'custom_field.created', field_dict(row))
    return field_dict(row)


def update_field(db, user, identity, body):
    need(user, CONFIGURE)
    row = db.scalar(select(CustomField).where(CustomField.tenant_id == user['tenant_id'], CustomField.id == identity).with_for_update())
    if row is None: raise HTTPException(404, 'Поле не найдено')
    check_version(row, body.version)
    before = field_dict(row)
    if body.label is not None: row.label = body.label
    if body.options is not None:
        options = clean_options(row.type, body.options)
        # Removing an option that values use would leave them invalid: keep the history readable.
        used = {v for v in db.scalars(select(CustomFieldValue.value).where(CustomFieldValue.tenant_id == row.tenant_id,
                CustomFieldValue.field_id == row.id)) if v is not None}
        missing = sorted(str(v) for v in used if v not in options)
        if missing: raise HTTPException(422, 'Вариант уже используется: ' + ', '.join(missing[:5]))
        row.options = options
    for name in ('required', 'active', 'position'):
        if getattr(body, name) is not None: setattr(row, name, getattr(body, name))
    log(db, user, 'custom_field.updated', {'before': before, 'after': field_dict(row)})
    return field_dict(row)


def parse(field, value):
    """A value of the field's type, or None to clear it."""
    if value is None or value == '':
        return None
    kind = field.type
    if kind == 'text':
        text = str(value).strip()
        if len(text) > 500: raise HTTPException(422, f'«{field.label}»: не больше 500 символов')
        return text or None
    if kind == 'number':
        try: number = Decimal(str(value).replace(' ', '').replace(',', '.'))
        except InvalidOperation: raise HTTPException(422, f'«{field.label}»: нужно число') from None
        if not number.is_finite() or abs(number) >= Decimal('1e12'): raise HTTPException(422, f'«{field.label}»: число вне диапазона')
        return format(number.normalize(), 'f')
    if kind == 'date':
        try: return date.fromisoformat(str(value)).isoformat()
        except ValueError: raise HTTPException(422, f'«{field.label}»: дата в формате ГГГГ-ММ-ДД') from None
    if kind == 'select':
        if value not in field.options: raise HTTPException(422, f'«{field.label}»: выберите вариант из списка')
        return value
    if kind == 'url':
        text = str(value).strip()
        if len(text) > 500 or not re.fullmatch(r'https?://\S+', text): raise HTTPException(422, f'«{field.label}»: ссылка http(s)://…')
        return text
    if kind == 'bool':
        if not isinstance(value, bool): raise HTTPException(422, f'«{field.label}»: да или нет')
        return value
    raise HTTPException(422, 'Неизвестный тип поля')


def visible_ids(db, user, entity, ids):
    """Objects of the tenant the viewer may read, preserving privacy rules."""
    ids = list(dict.fromkeys(i for i in ids if i))
    if not ids: return set()
    tenant = user['tenant_id']
    if entity == 'product':
        from ..models import SKU
        return set(db.scalars(select(SKU.id).where(SKU.tenant_id == tenant, SKU.id.in_(ids))))
    if entity == 'task':
        from ..models import Task
        from .task_visibility import query_visible_tasks
        return set(db.scalars(query_visible_tasks(user).with_only_columns(Task.id).where(Task.id.in_(ids))))
    if entity == 'supplier':
        from ..workspace_models import Supplier
        return set(db.scalars(select(Supplier.id).where(Supplier.tenant_id == tenant, Supplier.id.in_(ids))))
    if entity == 'expense':
        from ..opex_models import OpexEntry
        from .cash_ledger import visible_query
        return set(db.scalars(visible_query(db, user).with_only_columns(OpexEntry.id).where(OpexEntry.id.in_(ids))))
    return set()


def values(db, user, entity, ids):
    entity_access(user, entity)
    if len(ids) > 500: raise HTTPException(422, 'Не больше 500 объектов за запрос')
    allowed = visible_ids(db, user, entity, ids)
    active = {f.id: f for f in db.scalars(select(CustomField).where(CustomField.tenant_id == user['tenant_id'],
              CustomField.entity == entity, CustomField.active.is_(True)))}
    result = {i: {} for i in allowed}
    if allowed and active:
        for row in db.scalars(select(CustomFieldValue).where(CustomFieldValue.tenant_id == user['tenant_id'],
                CustomFieldValue.entity == entity, CustomFieldValue.object_id.in_(allowed), CustomFieldValue.field_id.in_(active))):
            result[row.object_id][active[row.field_id].key] = {'value': row.value, 'version': row.version}
    return {'items': result}


def save_values(db, user, entity, object_id, body):
    entity_access(user, entity, write=True)
    if object_id not in visible_ids(db, user, entity, [object_id]):
        raise HTTPException(404, 'Объект не найден')
    by_key = {f.key: f for f in db.scalars(select(CustomField).where(CustomField.tenant_id == user['tenant_id'],
              CustomField.entity == entity, CustomField.active.is_(True)))}
    unknown = sorted(set(body.values) - set(by_key))
    if unknown: raise HTTPException(422, 'Неизвестные поля: ' + ', '.join(unknown[:5]))
    changes = []
    for key, raw in body.values.items():
        field = by_key[key]
        value = parse(field, raw)
        row = db.scalar(select(CustomFieldValue).where(CustomFieldValue.tenant_id == user['tenant_id'],
              CustomFieldValue.field_id == field.id, CustomFieldValue.object_id == object_id).with_for_update())
        expected = (body.versions or {}).get(key)
        if row is None:
            if expected not in (None, 0): raise HTTPException(409, f'«{field.label}» изменилось. Обновите страницу')
            if value is None: continue
            row = CustomFieldValue(tenant_id=user['tenant_id'], entity=entity, field_id=field.id, object_id=object_id,
                                   value=value, version=1, updated_by=user['id'])
            db.add(row); changes.append({'key': key, 'label': field.label, 'before': None, 'after': value})
            continue
        if expected is not None and expected != row.version: raise HTTPException(409, f'«{field.label}» изменилось. Обновите страницу')
        if row.value == value: continue
        changes.append({'key': key, 'label': field.label, 'before': row.value, 'after': value})
        row.value, row.version, row.updated_by = value, row.version + 1, user['id']
    if changes:
        db.flush()
        log(db, user, 'custom_field.values_saved', {'entity': entity, 'object_id': object_id, 'changes': changes})
    return values(db, user, entity, [object_id])['items'].get(object_id, {})


def columns(db, tenant, entity):
    """Active fields for exports and AI table sources: (key, label, type)."""
    return [(f.key, f.label, f.type) for f in db.scalars(select(CustomField).where(CustomField.tenant_id == tenant,
            CustomField.entity == entity, CustomField.active.is_(True)).order_by(CustomField.position, CustomField.created_at))]


def raw_values(db, tenant, entity, ids):
    """Values without permission checks, for server-side sources that already checked access."""
    keys = {f.id: f.key for f in db.scalars(select(CustomField).where(CustomField.tenant_id == tenant, CustomField.entity == entity,
            CustomField.active.is_(True)))}
    result = {}
    if keys and ids:
        for row in db.scalars(select(CustomFieldValue).where(CustomFieldValue.tenant_id == tenant, CustomFieldValue.entity == entity,
                CustomFieldValue.object_id.in_(list(ids)), CustomFieldValue.field_id.in_(keys))):
            result.setdefault(row.object_id, {})[keys[row.field_id]] = row.value
    return result
