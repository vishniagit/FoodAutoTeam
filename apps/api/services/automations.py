"""«Если → то» automations (release 10).

An automation listens to one trigger (an event the platform already records), checks
its conditions against the event fields and runs its actions: create a task, notify
roles, fill an own field. The worker reads events after a per-tenant cursor, so an
automation never acts on history from before it existed. Each automation acts at most
once per event (unique run row). Events caused by automations are ignored, so
automations cannot trigger each other in a loop.
"""
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..automation_models import Automation, AutomationCursor, AutomationRun
from ..models import SKU, Audit, Notification, Task, now
from ..security import ROLES, permissions
from fastapi.encoders import jsonable_encoder
from .audit import log

CONFIGURE = 'automation.write'
SYSTEM = 'system:automation'
BATCH = 200
STATUS = {'open': 'Открыта', 'in_progress': 'В работе', 'waiting': 'Ждёт', 'done': 'Выполнена', 'cancelled': 'Отменена'}
PRODUCT_FIELDS = {'code': ('Код товара', 'text'), 'name': ('Название товара', 'text'), 'reason': ('Причина', 'text'),
                  'note': ('Комментарий', 'text')}
TASK_FIELDS = {'title': ('Название задачи', 'text'), 'role': ('Роль', 'role'), 'priority': ('Приоритет', 'text'),
               'type_code': ('Тип задачи', 'text'), 'source': ('Источник', 'text')}
TRIGGERS = {
    'anomaly.found': {'label': 'Резкий скачок или падение показателя', 'source': 'audit', 'action': 'anomaly.found', 'object': None,
                      'fields': {'kind': ('Тип', 'text'), 'object': ('Объект', 'text'), 'metric': ('Метрика', 'text'),
                                 'magnitude': ('Величина', 'number')}},
    'task.created': {'label': 'Создана задача', 'source': 'tasks', 'object': 'task', 'fields': TASK_FIELDS},
    'task.status': {'label': 'Задача сменила статус', 'source': 'tasks', 'object': 'task',
                    'fields': {**TASK_FIELDS, 'to_status': ('Новый статус', 'status'), 'from_status': ('Прежний статус', 'status')}},
    'product.paused': {'label': 'Товар поставлен на паузу', 'source': 'audit', 'action': 'catalog.paused', 'object': 'product', 'fields': PRODUCT_FIELDS},
    'product.archived': {'label': 'Товар выведен', 'source': 'audit', 'action': 'catalog.archived', 'object': 'product', 'fields': PRODUCT_FIELDS},
    'product.restored': {'label': 'Товар возвращён в работу', 'source': 'audit', 'action': 'catalog.restored', 'object': 'product', 'fields': PRODUCT_FIELDS},
    'finance.synced': {'label': 'Применена синхронизация таблицы', 'source': 'audit', 'action': 'finance.source_applied', 'object': None,
                       'fields': {'created': ('Новых строк', 'number'), 'changed': ('Изменённых строк', 'number')}},
    'field.changed': {'label': 'Изменено своё поле', 'source': 'audit', 'action': 'custom_field.values_saved', 'object': 'field',
                      'fields': {'entity': ('Объект', 'text'), 'key': ('Поле (ключ)', 'text'), 'label': ('Поле', 'text'), 'value': ('Новое значение', 'text')}},
}
OPERATORS = {'eq': 'равно', 'neq': 'не равно', 'contains': 'содержит', 'gt': 'больше', 'lt': 'меньше', 'empty': 'пусто', 'not_empty': 'не пусто'}
EVENT_ROLE = '$role'  # notify the role of the event's task
ACTIONS = {'create_task': 'Создать задачу', 'notify': 'Уведомить роли', 'set_field': 'Заполнить своё поле'}


def catalog():
    return {'triggers': [{'id': k, 'label': v['label'], 'fields': [{'id': f, 'label': l, 'type': t} for f, (l, t) in v['fields'].items()]}
                         for k, v in TRIGGERS.items()],
            'operators': [{'id': k, 'label': v} for k, v in OPERATORS.items()],
            'actions': [{'id': k, 'label': v} for k, v in ACTIONS.items()],
            'roles': [{'id': k, 'label': v} for k, v in ROLES.items()], 'event_role': {'id': EVENT_ROLE, 'label': 'Роль задачи из события'}, 'statuses': [{'id': k, 'label': v} for k, v in STATUS.items()]}


# ---------- validation ----------

def validate(db, user, trigger, conditions, actions):
    if trigger not in TRIGGERS: raise HTTPException(422, 'Неизвестное событие')
    fields = TRIGGERS[trigger]['fields']
    for c in conditions:
        if c['field'] not in fields: raise HTTPException(422, f'У события нет поля «{c["field"]}»')
        if c['op'] not in OPERATORS: raise HTTPException(422, 'Неизвестное условие')
    if not actions: raise HTTPException(422, 'Нужно хотя бы одно действие')
    for a in actions:
        kind = a['type']
        if kind not in ACTIONS: raise HTTPException(422, 'Неизвестное действие')
        if kind == 'create_task':
            if a.get('role') not in ROLES: raise HTTPException(422, 'Для задачи нужна роль')
            if not (a.get('title') or '').strip(): raise HTTPException(422, 'Для задачи нужно название')
            if a.get('type_code'):
                from .company_task_types import defaults
                defaults(db, user['tenant_id'], a['type_code'])
        if kind == 'notify':
            if not a.get('roles') or any(r not in ROLES and r != EVENT_ROLE for r in a['roles']): raise HTTPException(422, 'Выберите роли для уведомления')
            if EVENT_ROLE in a['roles'] and 'role' not in fields: raise HTTPException(422, 'У события нет роли')
            if not (a.get('text') or '').strip(): raise HTTPException(422, 'Нужен текст уведомления')
        if kind == 'set_field':
            if TRIGGERS[trigger]['object'] not in ('product', 'task'): raise HTTPException(422, 'Своё поле можно заполнить только у товара или задачи')
            from ..custom_models import CustomField
            entity = TRIGGERS[trigger]['object']
            field = db.scalar(select(CustomField).where(CustomField.tenant_id == user['tenant_id'], CustomField.entity == entity,
                              CustomField.key == a.get('field_key'), CustomField.active.is_(True)))
            if field is None: raise HTTPException(422, 'Своё поле не найдено')
            from .customization import parse
            parse(field, a.get('value'))


def auto_dict(row):
    return {'id': row.id, 'name': row.name, 'active': row.active, 'trigger': row.trigger, 'conditions': row.conditions,
            'actions': row.actions, 'version': row.version, 'run_count': row.run_count, 'last_run_at': row.last_run_at,
            'last_error': row.last_error}


def need(user):
    if CONFIGURE not in permissions(user): raise HTTPException(403, 'Автоматизации настраивает руководитель или администратор')


def listing(db, user):
    need(user)
    rows = db.scalars(select(Automation).where(Automation.tenant_id == user['tenant_id']).order_by(Automation.created_at))
    return {'items': [auto_dict(r) for r in rows], **catalog()}


def create(db, user, body):
    need(user)
    conditions, actions = [c.model_dump() for c in body.conditions], [a.model_dump(exclude_none=True) for a in body.actions]
    validate(db, user, body.trigger, conditions, actions)
    if db.query(Automation).filter(Automation.tenant_id == user['tenant_id']).count() >= 100:
        raise HTTPException(422, 'Не больше 100 автоматизаций')
    row = Automation(tenant_id=user['tenant_id'], name=body.name, active=body.active, trigger=body.trigger, conditions=conditions,
                     actions=actions, version=1, created_by=user['id'], run_count=0)
    db.add(row); db.flush()
    start_cursor(db, user['tenant_id'], TRIGGERS[body.trigger]['source'])
    log(db, user, 'automation.created', jsonable_encoder(auto_dict(row)))
    return auto_dict(row)


def update(db, user, identity, body):
    need(user)
    row = db.scalar(select(Automation).where(Automation.tenant_id == user['tenant_id'], Automation.id == identity).with_for_update())
    if row is None: raise HTTPException(404, 'Автоматизация не найдена')
    if row.version != body.version: raise HTTPException(409, 'Автоматизация изменилась. Обновите страницу')
    before = auto_dict(row)
    trigger = body.trigger or row.trigger
    conditions = [c.model_dump() for c in body.conditions] if body.conditions is not None else row.conditions
    actions = [a.model_dump(exclude_none=True) for a in body.actions] if body.actions is not None else row.actions
    validate(db, user, trigger, conditions, actions)
    row.trigger, row.conditions, row.actions = trigger, conditions, actions
    if body.name is not None: row.name = body.name
    if body.active is not None: row.active = body.active
    row.version += 1
    if row.active: start_cursor(db, user['tenant_id'], TRIGGERS[trigger]['source'])
    log(db, user, 'automation.updated', jsonable_encoder({'before': before, 'after': auto_dict(row)}))
    return auto_dict(row)


def runs(db, user, identity, limit=50):
    need(user)
    rows = db.scalars(select(AutomationRun).where(AutomationRun.tenant_id == user['tenant_id'], AutomationRun.automation_id == identity)
                      .order_by(AutomationRun.created_at.desc()).limit(limit))
    from . import attention_rules, dd2_attention
    settings = attention_rules.read(db, user)
    return {'items': [{'event_key': r.event_key, 'status': r.status, 'detail': r.detail, 'at': r.created_at,
                       'attention': dd2_attention.error(settings, r.status)} for r in rows]}


# ---------- events ----------

def start_cursor(db, tenant, source):
    if db.scalar(select(AutomationCursor).where(AutomationCursor.tenant_id == tenant, AutomationCursor.source == source)) is None:
        db.add(AutomationCursor(tenant_id=tenant, source=source, position_at=now(), position_id=''))
        db.flush()


def task_events(db, tenant, after_at, after_id, limit=BATCH):
    from ..task_transition_models import TaskTransitionFact as Fact
    rows = list(db.scalars(select(Fact).where(Fact.tenant_id == tenant, or_(Fact.created_at > after_at,
                and_(Fact.created_at == after_at, Fact.id > after_id))).order_by(Fact.created_at, Fact.id).limit(limit)))
    tasks = {t.id: t for t in db.scalars(select(Task).where(Task.tenant_id == tenant, Task.id.in_({r.task_id for r in rows})))}
    events = []
    for fact in rows:
        task = tasks.get(fact.task_id)
        trigger = 'task.created' if fact.kind == 'created' else 'task.status'
        caused = task is not None and task.source == 'condition.automation'
        fields = {'title': task.title if task else '', 'role': fact.task_role, 'priority': task.priority if task else None,
                  'type_code': fact.task_type_code, 'source': task.source if task else None,
                  'to_status': fact.to_status, 'from_status': fact.from_status}
        events.append({'key': 'f:' + fact.id, 'trigger': trigger, 'at': fact.created_at, 'id': fact.id, 'caused': caused,
                       'object_id': fact.task_id, 'fields': fields})
    return events


def audit_events(db, tenant, after_at, after_id, limit=BATCH):
    actions = {v['action']: k for k, v in TRIGGERS.items() if v['source'] == 'audit'}
    rows = list(db.scalars(select(Audit).where(Audit.tenant_id == tenant, Audit.action.in_(actions), or_(Audit.created_at > after_at,
                and_(Audit.created_at == after_at, Audit.id > after_id))).order_by(Audit.created_at, Audit.id).limit(limit)))
    events = []
    for row in rows:
        detail, trigger = row.detail or {}, actions[row.action]
        base = {'key': 'a:' + row.id, 'trigger': trigger, 'at': row.created_at, 'id': row.id, 'caused': row.actor == SYSTEM}
        if trigger == 'field.changed':
            for i, change in enumerate(detail.get('changes') or []):
                events.append({**base, 'key': f'a:{row.id}:{i}', 'object_id': detail.get('object_id'),
                               'fields': {'entity': detail.get('entity'), 'key': change.get('key'), 'label': change.get('label'),
                                          'value': change.get('after')}})
            continue
        if TRIGGERS[trigger]['object'] == 'product':
            sku = db.get(SKU, detail.get('id')) if detail.get('id') else None
            fields = {'code': detail.get('code'), 'name': sku.name if sku else None, 'reason': detail.get('reason'), 'note': detail.get('note')}
        else:
            fields = {k: detail.get(k) for k in TRIGGERS[trigger]['fields']}
        events.append({**base, 'object_id': detail.get('id'), 'fields': fields})
    return events


def matches(conditions, fields):
    for c in conditions:
        value, wanted = fields.get(c['field']), c.get('value')
        text = '' if value is None else str(value)
        op = c['op']
        if op == 'empty' and text: return False
        if op == 'not_empty' and not text: return False
        if op == 'eq' and text.casefold() != str(wanted or '').casefold(): return False
        if op == 'neq' and text.casefold() == str(wanted or '').casefold(): return False
        if op == 'contains' and str(wanted or '').casefold() not in text.casefold(): return False
        if op in ('gt', 'lt'):
            try: left, right = Decimal(text), Decimal(str(wanted))
            except (InvalidOperation, ValueError): return False
            if (op == 'gt' and not left > right) or (op == 'lt' and not left < right): return False
    return True


def render(template, fields):
    text = template
    for key, value in fields.items():
        text = text.replace('{' + key + '}', '' if value is None else str(STATUS.get(value, value)))
    return text.strip()


def act(db, tenant, automation, event):
    from .operations import exception_task
    done = []
    system = {'id': SYSTEM, 'tenant_id': tenant, 'roles': ['admin'], 'name': 'Автоматизация'}
    for action in automation.actions:
        kind = action['type']
        if kind == 'create_task':
            ref = f'{automation.id}:{event["key"]}'
            task = exception_task(db, tenant, 'condition.automation', ref, render(action['title'], event['fields'])[:200] or automation.name,
                                  action['role'], priority=action.get('priority') or 'normal', days=action.get('due_days') or 1)
            if action.get('type_code'):
                from .company_task_types import defaults
                kind_row = defaults(db, tenant, action['type_code'])
                task.type_code, task.checklist = kind_row.code, [{'key': f'step_{i+1}', 'label': t, 'done': False} for i, t in enumerate(kind_row.checklist)]
                task.stage = kind_row.stages[0] if kind_row.stages else None
            if event['object_id'] and TRIGGERS[event['trigger']]['object'] == 'product':
                task.object_ref = event['object_id']
            done.append({'type': kind, 'task_id': task.id})
        elif kind == 'notify':
            text = render(action['text'], event['fields'])[:250]
            roles = {event['fields'].get('role') if r == EVENT_ROLE else r for r in action['roles']} - {None}
            for role in sorted(roles):
                db.add(Notification(tenant_id=tenant, kind='automation', object_ref=f'{automation.id}:{event["key"]}:{role}'[:250],
                                    role=role, title=text))
            done.append({'type': kind, 'roles': action['roles']})
        elif kind == 'set_field':
            from .customization import save_values
            from types import SimpleNamespace
            entity = TRIGGERS[event['trigger']]['object']
            save_values(db, system, entity, event['object_id'], SimpleNamespace(values={action['field_key']: action.get('value')}, versions=None))
            done.append({'type': kind, 'field_key': action['field_key']})
    return done


def process(db, tenant, events, automations):
    stats = {'events': len(events), 'done': 0, 'skipped': 0, 'failed': 0}
    for event in events:
        if event['caused']: continue
        for automation in automations:
            if automation.trigger != event['trigger']: continue
            if db.scalar(select(AutomationRun.id).where(AutomationRun.tenant_id == tenant, AutomationRun.automation_id == automation.id,
                         AutomationRun.event_key == event['key'])):
                continue
            if not matches(automation.conditions, event['fields']):
                continue
            try:
                with db.begin_nested():
                    detail = {'actions': act(db, tenant, automation, event), 'fields': {k: v for k, v in event['fields'].items() if v is not None}}
                    db.add(AutomationRun(tenant_id=tenant, automation_id=automation.id, event_key=event['key'], status='done', detail=detail))
                automation.run_count += 1; automation.last_run_at = now(); automation.last_error = None
                stats['done'] += 1
            except Exception as error:
                message = getattr(error, 'detail', None) or type(error).__name__
                db.add(AutomationRun(tenant_id=tenant, automation_id=automation.id, event_key=event['key'], status='failed',
                                     detail={'error': str(message)[:300]}))
                automation.last_error = str(message)[:500]
                stats['failed'] += 1
    return stats


def tick(engine, instant=None):
    """Worker stage: every tenant with active automations, each event source after its cursor."""
    result = {'tenants': 0, 'events': 0, 'done': 0, 'failed': 0}
    with Session(engine) as db:
        tenants = set(db.scalars(select(Automation.tenant_id).where(Automation.active.is_(True))))
    for tenant in tenants:
        with Session(engine) as db:
            automations = list(db.scalars(select(Automation).where(Automation.tenant_id == tenant, Automation.active.is_(True))
                                          .with_for_update(skip_locked=True)))
            if not automations: continue
            for source, reader in (('tasks', task_events), ('audit', audit_events)):
                if not any(TRIGGERS[a.trigger]['source'] == source for a in automations): continue
                cursor = db.scalar(select(AutomationCursor).where(AutomationCursor.tenant_id == tenant, AutomationCursor.source == source)
                                   .with_for_update())
                if cursor is None:
                    start_cursor(db, tenant, source); continue
                events = reader(db, tenant, cursor.position_at, cursor.position_id)
                if not events: continue
                stats = process(db, tenant, events, automations)
                last = events[-1]
                cursor.position_at, cursor.position_id = last['at'], last['id']
                result['events'] += stats['events']; result['done'] += stats['done']; result['failed'] += stats['failed']
            db.commit()
            result['tenants'] += 1
    return result


def trial(db, user, body, days=30):
    """Which of the last month's events would fire this automation (nothing is changed)."""
    need(user)
    conditions = [c.model_dump() for c in body.conditions]
    validate(db, user, body.trigger, conditions, [a.model_dump(exclude_none=True) for a in body.actions])
    since = now() - timedelta(days=days)
    reader = task_events if TRIGGERS[body.trigger]['source'] == 'tasks' else audit_events
    events = [e for e in reader(db, user['tenant_id'], since, '', limit=2000) if e['trigger'] == body.trigger and not e['caused']]
    hits = [e for e in events if matches(conditions, e['fields'])]
    return {'checked': len(events), 'matched': len(hits),
            'examples': [{'at': e['at'], 'fields': {k: v for k, v in e['fields'].items() if v is not None}} for e in hits[-10:]]}
