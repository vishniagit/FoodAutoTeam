"""Task queue: what is overdue, due today, this week or later, with the product
and the screen each task is about, and the task's own history."""
from . import calc_settings
from ..security import effective_roles
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy import or_, select, func
from ..models import SKU, Task, Audit, now
from ..security import ROLES, permissions
from ..marketplace_work_models import MarketplaceOffer as Offer, MarketplaceAccount as Account
from ..task_transition_models import TaskTransitionFact as Transition
from ..workspace_models import Employee, Review
from .task_access import can_work
from .task_visibility import COMMITTEE_LAUNCH_SOURCE_PREFIX, INTEGRATION_REQUEST_SOURCE, query_visible_tasks
from .sla import utc
from .workload_v2 import source_name

ZONE = ZoneInfo('Europe/Moscow')
ACTIVE = ('open', 'in_progress', 'waiting')
CLOSED = ('done', 'cancelled')
LIMIT = 300
BUCKETS = ('overdue', 'today', 'week', 'later')
NEXT = {'open': 'in_progress', 'in_progress': 'done'}
# What the generated task is about and where to act on it.
LINKS = {'v2.s1': ('/supply', 'Что заказать'), 'v2.s2': ('/supply/stock', 'Остатки на площадках'), 'v2.s3': ('/sales/signals', 'Падение продаж'), 'v2.s5': ('/sales/ads', 'Реклама WB'), 'v2.s6': ('/sales/reviews', 'Отзывы'),
         'v2.s7': ('/sales/reviews/insights', 'Аналитика отзывов'), 'v2.s8': ('/products/quality', 'Качество данных'),
         'marketplace_mapping': ('/products/quality', 'Качество данных'), 'v2.s9': ('/products/content', 'Контент карточек'),
         'v2.s13': ('/settings/integrations', 'Подключения'), 'marketplace_sync': ('/settings/integrations', 'Подключения'),
         'v2.s15': ('/sales/reviews/questions', 'Вопросы покупателей'), 'v2.s18': ('/supply/wb', 'Запас на складах WB'), 'marketplace_stockout': ('/supply/stock', 'Остатки'),
         'recurring': ('/tasks/recurring', 'Повторяющиеся задачи'), 'process': ('/team/processes', 'Процессы'), 'marketplace_costs': ('/finance', 'Прибыль'), 'marketplace_finance': ('/finance/payouts', 'Выплаты')}
STATUS = {'open': 'К выполнению', 'in_progress': 'В работе', 'waiting': 'Ожидает решения', 'done': 'Готово', 'cancelled': 'Отменено'}


def bucket(task, at):
    return due_bucket(task.due_at, at)


def due_bucket(value, at):
    if value is None: return None
    due = utc(value)
    if due < at: return 'overdue'
    local = at.astimezone(ZONE)
    end = local.replace(hour=0, minute=0, second=0, microsecond=0)+timedelta(days=1)
    if due < end: return 'today'
    return 'week' if due < end+timedelta(days=6) else 'later'


def sku_of(task, skus, refs):
    """The product a task is about: its reference starts with the product id, names a card or a review."""
    ref = task.object_ref or ''
    first = ref.split(':')[0]
    if first in skus: return first
    if task.source == 'v2.s6': return refs.get(ref)
    if task.source in ('v2.s9', 'v2.content') and ref in refs: return refs[ref]
    card = ref.split(':')[-1] if task.source in ('v2.s9', 'v2.content') else None
    return refs.get(card) if card and ref.count(':') <= 1 else None


def link(task, sku_id):
    ref, source = task.object_ref or '', task.source
    if source == INTEGRATION_REQUEST_SOURCE and ref:
        from .integration_requests import stream_href
        return stream_href(ref.split(':', 1)[0]), 'Открыть поток в интеграциях'
    if (task.sla_snapshot or {}).get('signal_group'):
        return LINKS.get(source, ('/operations', 'Все сигналы'))
    if source.startswith(COMMITTEE_LAUNCH_SOURCE_PREFIX):
        return (task.sla_snapshot or {}).get('committee_launch', {}).get('href'), 'План запуска'
    if source.startswith('development_') and ref: return f'/products/development?dossier={ref}', 'Досье разработки'
    if source.startswith('discovery_check_') and ref: return f'/products/discovery?candidate={ref}', 'Кандидат исследования'
    if source.startswith('lifecycle_') and ref: return '/operations?rule=' + source.removeprefix('lifecycle_'), 'Контроль отклонений'
    if source in ('v2.s2', 'v2.s16') and sku_id: return f'/products/{sku_id}/stock', 'Запас товара'
    if source in ('v2.s3', 'v2.s17') and sku_id: return f'/products/{sku_id}/sales', 'Продажи товара'
    if source == 'v2.s9' and sku_id: return f'/products/{sku_id}/content', 'Контент товара'
    if source == 'content_review': return '/products/content', 'Согласовать материалы'
    if source in ('idea_committee_review', 'idea_sku_request', 'idea_supplier_search'): return '/products/ideas', 'Идеи и запуск'
    if source == 'v2.content': return (f'/products/{sku_id}/content', 'Контент товара') if sku_id else ('/products/content', 'Контент карточек')
    if source == 'v2.price' and sku_id: return f'/sales/prices/preview?sku={sku_id}', 'Изменение цены'
    if source == 'card_audit' and sku_id: return f'/products/{sku_id}?tab=audit', 'Аудит карточки'
    if source == 'v2.s6' and ref: return f'/sales/reviews/drafts?review={ref}', 'Ответить на отзыв'
    if source in ('lot_expiring', 'lot_quarantine') and ref: return f'/supply/lots?lot={ref}', 'Партия'
    if source in ('inventory_disposal_approve', 'inventory_disposal_execute') and ref: return f'/supply/lots?disposal={ref}', 'Списание партии'
    if source == 'quality_doc_expiring' and ref: return f'/products/documents?doc={ref}', 'Документ качества'
    if source == 'contract_review' and ref: return f'/supply/contracts?contract={ref}', 'Договор'
    if source == 'crm_followup' and ref: return f'/sales/clients?step={ref}', 'Сделка'
    if source in ('purchase_order_approve', 'purchase_payment', 'supply_delayed', 'acceptance_mismatch', 'quality_claim') and ref: return f'/supply/orders/{ref}', 'Заказ поставщику'
    if source == 'recurring' and sku_id: return f'/products/{sku_id}', 'Карточка товара'
    if source in LINKS: return LINKS[source]
    if sku_id: return f'/products/{sku_id}', 'Карточка товара'
    return None, None


def lookups(db, tenant, tasks):
    firsts = {(t.object_ref or '').split(':')[0] for t in tasks if t.object_ref}
    cards = {(t.object_ref or '').split(':')[-1] for t in tasks if t.object_ref and t.source in ('v2.s9', 'v2.content')}
    # Card and review references that lead to a product.
    refs = {}
    if cards:
        offers = db.execute(select(Offer,Account.provider).join(Account,
            (Account.id == Offer.account_id) & (Account.tenant_id == Offer.tenant_id)).where(
            Offer.tenant_id == tenant, Offer.external_sku.in_(cards), Offer.sku_id.is_not(None))).all()
        aliases = {}
        for offer, provider in offers:
            refs[provider+':'+offer.account_id+':'+offer.external_sku] = offer.sku_id
            for alias in (offer.external_sku,provider+':'+offer.external_sku):
                aliases.setdefault(alias,[]).append(offer.sku_id)
        refs.update({alias:ids[0] for alias,ids in aliases.items() if len(ids)==1})
    reviews = {t.object_ref for t in tasks if t.source == 'v2.s6' and t.object_ref}
    if reviews:
        refs.update(db.execute(select(Review.id, Review.sku_id).where(Review.tenant_id == tenant, Review.id.in_(reviews), Review.sku_id.is_not(None))).all())
    ids = firsts | set(refs.values())
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_(ids)))} if ids else {}
    staff = {e.id: e for e in db.scalars(select(Employee).where(Employee.tenant_id == tenant))}
    return skus, refs, staff


def item(db, user, task, at, skus, refs, staff):
    sku_id = sku_of(task, skus, refs)
    href, label = link(task, sku_id)
    due = utc(task.due_at) if task.due_at else None
    employee = staff.get(task.assignee_id)
    steps = [step for step in (task.checklist or []) if isinstance(step, dict) and 'key' in step and 'label' in step]
    progress = {'total': len(steps), 'done': sum(bool(step.get('done')) for step in steps),
                'next': next((step['label'] for step in steps if not step.get('done')), None)}
    title = ('Проверить выплату площадки, по которой внесли расхождение'
             if task.source == 'finance_payout_mismatch'
             and task.title == 'Проверить ручное исключение сверки ожидаемой выплаты' else task.title)
    return {'id': task.id, 'title': title, 'status': task.status, 'status_name': STATUS.get(task.status, task.status),
            'priority': task.priority, 'role': task.role, 'role_name': ROLES.get(task.role, task.role),
            'source': task.source, 'source_name': 'Поставлена вручную' if task.source == 'manual' else source_name(task.source),
            'automatic': task.source not in ('manual', 'recurring', 'process'), 'due_at': due.isoformat() if due else None, 'created_at': utc(task.created_at).isoformat(),
            'bucket': bucket(task, at) if task.status in ACTIVE else None,
            'overdue_days': (at-due).days if task.status in ACTIVE and due is not None and due < at else 0,
            'product': {'id': sku_id, 'name': skus[sku_id].name, 'code': skus[sku_id].code} if sku_id in skus else None,
            'href': href, 'link_label': label, 'assignee_id': task.assignee_id, 'assignee_name': employee.name if employee else None,
            'version': task.version, 'can_update': can_work(db, task, user, employee=employee),
            'next': NEXT.get(task.status), 'progress': progress}


def tally(items, key):
    names, counts = {}, {}
    for i in items:
        names[i[key]] = i[key+'_name']
        counts[i[key]] = counts.get(i[key], 0)+1
    return sorted(({'key': k, 'name': names[k], 'count': c} for k, c in counts.items()), key=lambda r: (-r['count'], r['name']))


def happened(fact):
    if fact.kind == 'created': return 'поставлена вручную' if fact.mode == 'manual' else 'создана по расписанию' if fact.source_kind == 'schedule.recurring' else 'поставлена запуском процесса' if fact.source_kind == 'process.run' else 'создана правилом'
    if fact.mode == 'manual': return 'вручную'
    if fact.source_kind == 'condition.product_archived': return 'отменена: товар убран в архив'
    return 'закрылась сама: причины больше нет' if fact.to_status == 'done' else 'изменило правило'


def closing(db, tenant, tasks, items):
    """When and how each closed task closed: its latest status change."""
    last = {}
    for f in db.scalars(select(Transition).where(Transition.tenant_id == tenant, Transition.kind == 'status_changed',
            Transition.task_id.in_([t.id for t in tasks])).order_by(Transition.new_version)):
        last[f.task_id] = f
    for i, t in zip(items, tasks):
        f = last.get(t.id)
        i['closed_at'] = utc(f.event_at if f else t.updated_at).isoformat()
        i['closed_how'] = None if not f else 'вручную' if f.mode == 'manual' else 'товар убран в архив' if f.source_kind == 'condition.product_archived' else 'сама: причины больше нет' if f.to_status == 'done' else 'правилом'


def queue(db, user, *, closed=False, scope='team', limit=LIMIT, q='', role='', source='', status='', view='', sort='due'):
    at = utc(now())
    query = query_visible_tasks(user)
    closed_days = calc_settings.get(db, user['tenant_id'], 'tasks.closed_days')
    if closed:
        query = query.where(Task.status.in_(CLOSED), Task.updated_at >= at-timedelta(days=closed_days)).order_by(Task.updated_at.desc())
    else:
        query = query.where(Task.status.in_(ACTIVE)).order_by(Task.due_at, Task.id)
    if scope == 'mine':
        own = select(Employee.id).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id'], Employee.active.is_(True))
        query = query.where(Task.assignee_id.in_(own))
    from .search import contains_text
    if role: query = query.where(Task.role == role)
    if source: query = query.where(Task.source == source)
    if status: query = query.where(Task.status == status)
    for word in q.split():
        product_refs = select(SKU.id).where(SKU.tenant_id == user['tenant_id'], contains_text(db, (SKU.name, SKU.code), word))
        employees = select(Employee.id).where(Employee.tenant_id == user['tenant_id'], contains_text(db, (Employee.name,), word))
        query = query.where(or_(contains_text(db, (Task.title,), word), Task.assignee_id.in_(employees), Task.object_ref.in_(product_refs), select(SKU.id).where(SKU.tenant_id == user['tenant_id'], contains_text(db, (SKU.name, SKU.code), word), Task.object_ref.startswith(SKU.id)).exists(), Task.object_ref.in_(select(Offer.external_sku).where(Offer.tenant_id == user['tenant_id'], Offer.sku_id.in_(product_refs)))))
    if not closed and view in BUCKETS:
        end = (at.astimezone(ZONE).replace(hour=0,minute=0,second=0,microsecond=0)+timedelta(days=1)).astimezone(timezone.utc)
        windows = {'overdue': Task.due_at < at, 'today': (Task.due_at >= at) & (Task.due_at < end),
            'week': (Task.due_at >= end) & (Task.due_at < end+timedelta(days=6)), 'later': Task.due_at >= end+timedelta(days=6)}
        query = query.where(windows[view])
    if sort == 'priority': query = query.order_by(None).order_by((Task.priority == 'high').desc(), Task.due_at, Task.id)
    elif sort == 'newest': query = query.order_by(None).order_by(Task.created_at.desc(), Task.id)
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    tasks = list(db.scalars(query.limit(limit)))
    more = total > limit
    skus, refs, staff = lookups(db, user['tenant_id'], tasks)
    items = [item(db, user, t, at, skus, refs, staff) for t in tasks]
    if closed: closing(db, user['tenant_id'], tasks, items)
    deadlines = [] if closed else list(db.scalars(query.with_only_columns(Task.due_at).order_by(None)))
    buckets = dict.fromkeys(BUCKETS, 0)
    for due in deadlines:
        if due is not None: buckets[due_bucket(due, at)] += 1
    return {'items': items, 'closed': closed, 'more': more, 'closed_days': closed_days,
            'total': total, 'scope': scope,
            'buckets': buckets,
            'roles': [{'key':key,'name':ROLES.get(key,key),'count':count} for key,count in db.execute(query.order_by(None).with_only_columns(Task.role,func.count()).group_by(Task.role))], 'sources': [{'key':key,'name':'Поставлена вручную' if key=='manual' else source_name(key),'count':count} for key,count in db.execute(query.order_by(None).with_only_columns(Task.source,func.count()).group_by(Task.source))]}


def detail(db, user, task):
    at = utc(now())
    skus, refs, staff = lookups(db, user['tenant_id'], [task])
    result = item(db, user, task, at, skus, refs, staff)
    facts = db.scalars(select(Transition).where(Transition.tenant_id == user['tenant_id'], Transition.task_id == task.id).order_by(Transition.new_version, Transition.created_at))
    result['history'] = [{'at': utc(f.event_at).isoformat(), 'from': STATUS.get(f.from_status) if f.from_status else None, 'to': STATUS.get(f.to_status, f.to_status),
                          'how': happened(f)} for f in facts]
    result['history'] = sorted(result['history']+edits(db, user, task, staff), key=lambda h: h['at'])
    result['object_ref'] = task.object_ref
    result['assignee_id'] = task.assignee_id
    result['assignees'] = assignees(user, task, staff, db)
    result['can_reschedule'] = task.status in ACTIVE and result['can_update'] and 'tasks.write' in permissions(user)
    result['due_on'] = utc(task.due_at).astimezone(ZONE).date().isoformat() if task.due_at else None
    result['checklist'] = [{'key': i['key'], 'label': i['label'], 'done': bool(i.get('done'))} for i in (task.checklist or []) if isinstance(i, dict) and 'key' in i and 'label' in i]
    result['checklist_fixed'] = typed(task)
    result['signal_group'] = (task.sla_snapshot or {}).get('signal_group')
    result['grouped_into'] = (task.sla_snapshot or {}).get('grouped_into')
    result['context'] = context(db, user, task)
    from .chat_messages import task_origin
    origin = task_origin(db, user, task)
    if origin: result['chat_origin'] = origin
    # Other open tasks about the same product: often one cause behind them.
    product = result['product']['id'] if result['product'] else None
    result['related'] = [{k: t[k] for k in ('id', 'title', 'source_name', 'role_name', 'bucket', 'overdue_days', 'due_at', 'status_name')}
                         for t in for_product(db, user, product, shown=0)['open'] if t['id'] != task.id][:10] if product else []
    return result


EDITS = ('task.due_changed', 'task.assigned', 'task.details_changed')


def edits(db, user, task, staff):
    """Due date and assignee changes made by people, from the audit log."""
    people = {e.subject: e.name for e in staff.values() if e.subject}
    result = []
    for a in db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.action.in_(EDITS), Audit.detail['id'].as_string() == task.id)):
        d, who = a.detail, people.get(a.actor)
        if a.action == 'task.due_changed':
            text = 'Без срока' if d['after'] is None else 'Срок перенесён на '+f"{date.fromisoformat(d['after']):%d.%m.%Y}"
        elif a.action == 'task.details_changed':
            text = 'Изменены название или приоритет'
        else:
            text = 'Исполнитель: '+staff[d['after']].name if d.get('after') in staff else 'Исполнитель снят'
        how={'team_roles':'по рабочим ролям','signal_grouping':'при объединении сигналов'}.get(d.get('basis'),'вручную')
        result.append({'at': utc(a.created_at).isoformat(), 'from': None, 'to': text, 'how': how+(' · '+who if who else '')})
    return result


def assignees(user, task, staff, db=None):
    from .role_policies import bases_for_codes
    """Who the task may be given to: a manager picks anyone with its role, others take a free task."""
    if task.status not in ACTIVE or 'tasks.write' not in permissions(user): return []
    people = sorted((e for e in staff.values() if e.active and task.role in (bases_for_codes(db, e.tenant_id, e.roles or []) if db is not None else e.roles or [])), key=lambda e: e.name)
    if 'team.write' not in permissions(user):
        people = [e for e in people if e.subject == user['id'] and task.assignee_id in (None, e.id)]
    return [{'id': e.id, 'name': e.name, 'is_self': e.subject == user['id']} for e in people]


def typed(task):
    """A task from a template keeps the template's steps: they are ticked, not edited."""
    from ..domains.task_types import CATALOG
    return task.type_code in CATALOG


def set_checklist(db, user, task, items, version):
    """Steps of the task: added, ticked and removed by the person doing it."""
    from uuid import uuid4
    from fastapi import HTTPException
    from .operations import claim
    from .audit import log
    if task.status not in ACTIVE: raise HTTPException(422, 'Чек-лист закрытой задачи не меняется')
    if not can_work(db, task, user): raise HTTPException(403, 'Задача назначена другому исполнителю')
    before = [i for i in (task.checklist or []) if isinstance(i, dict) and 'key' in i]
    known = {i['key']: i for i in before}
    if typed(task) and ([i.key for i in items] != [i['key'] for i in before] or any(i.label.strip() != known[i.key]['label'] for i in items)):
        raise HTTPException(422, 'Пункты типовой задачи можно только отмечать')
    if any(i.key and i.key not in known for i in items): raise HTTPException(422, 'Пункт не найден. Обновите страницу')
    after = [{'key': i.key or 'step_'+uuid4().hex[:8], 'label': i.label.strip(), 'done': i.done} for i in items]
    if any(len(i['label']) < 1 for i in after): raise HTTPException(422, 'Пункт не может быть пустым')
    claim(db, task, version)
    task.checklist = after
    log(db, user, 'task.checklist_changed', {'id': task.id, 'done': sum(i['done'] for i in after), 'total': len(after)})


def reschedule(db, user, task, due_on, version):
    """Move the due date: the end of the working day on the chosen date, Moscow time."""
    from fastapi import HTTPException
    from .operations import claim
    from .audit import log
    if task.source.startswith(COMMITTEE_LAUNCH_SOURCE_PREFIX):
        raise HTTPException(409, 'Измените срок в плане запуска')
    if task.status not in ACTIVE: raise HTTPException(422, 'Срок закрытой задачи не меняется')
    if not can_work(db, task, user): raise HTTPException(403, 'Задача назначена другому исполнителю')
    today = utc(now()).astimezone(ZONE).date()
    if not today <= due_on <= today+timedelta(days=365): raise HTTPException(422, 'Выберите дату от сегодня до года вперёд')
    before = utc(task.due_at).astimezone(ZONE).date() if task.due_at else None
    claim(db, task, version)
    task.due_at = datetime.combine(due_on, time(18), tzinfo=ZONE).astimezone(timezone.utc)
    log(db, user, 'task.due_changed', {'id': task.id, 'before': before.isoformat() if before else None, 'after': due_on.isoformat()})


def for_product(db, user, sku_id, days=None, shown=None):
    days = calc_settings.get(db, user['tenant_id'], 'tasks.product_days') if days is None else days
    shown = calc_settings.get(db, user['tenant_id'], 'tasks.product_top') if shown is None else shown
    """Open tasks about a product and those closed lately: its reference starts with
    the product id, or names one of its cards or reviews."""
    tenant, at = user['tenant_id'], utc(now())
    cards = [e for e, in db.execute(select(Offer.external_sku).where(Offer.tenant_id == tenant, Offer.sku_id == sku_id))]
    reviews = [r for r, in db.execute(select(Review.id).where(Review.tenant_id == tenant, Review.sku_id == sku_id))]
    refs = {sku_id, *cards, *('ozon:'+c for c in cards), *reviews}
    about = or_(Task.object_ref.in_(refs), Task.object_ref.startswith(sku_id+':', autoescape=True))
    tasks = list(db.scalars(query_visible_tasks(user).where(about, or_(Task.status.in_(ACTIVE), Task.updated_at >= at-timedelta(days=days)))
                            .order_by(Task.due_at, Task.id).limit(LIMIT)))
    skus, refs, staff = lookups(db, tenant, tasks)
    active = [t for t in tasks if t.status in ACTIVE]
    done = sorted((t for t in tasks if t.status in CLOSED), key=lambda t: utc(t.updated_at), reverse=True)
    closed = [item(db, user, t, at, skus, refs, staff) for t in done[:shown]]
    closing(db, tenant, done[:shown], closed)
    return {'open': [item(db, user, t, at, skus, refs, staff) for t in active], 'closed': closed, 'closed_total': len(done), 'days': days}


# Open rule tasks that mark a product as needing attention in the registry.
PROBLEMS = {'v2.s2': ('stock', 'Нет на площадке', 'error'), 'v2.s3': ('sales', 'Падают продажи', 'warning'),
            'v2.s7': ('rating', 'Падает оценка', 'warning'), 'v2.s6': ('review', 'Плохой отзыв', 'warning'),
            'v2.s9': ('card', 'Ошибка в карточке', 'warning'), 'v2.content': ('card', 'Ошибка в карточке', 'warning'),
            'v2.s5': ('ads', 'Дорогая реклама', 'warning'), 'v2.price': ('price', 'Изменить цену', 'neutral')}
KINDS = {key: (label, tone) for key, label, tone in PROBLEMS.values()}


def problems(db, user):
    """Product id → its open problems, each kind once with the number of tasks."""
    tasks = list(db.scalars(query_visible_tasks(user).where(Task.status.in_(ACTIVE), Task.source.in_(PROBLEMS))))
    skus, refs, _ = lookups(db, user['tenant_id'], tasks)
    from .sku_lifecycle import OFF
    off = set(db.scalars(select(SKU.id).where(SKU.tenant_id == user['tenant_id'], SKU.status.in_(OFF))))
    result = {}
    for t in tasks:
        sku_id = sku_of(t, skus, refs)
        if not sku_id or sku_id in off: continue
        key = PROBLEMS[t.source][0]
        kinds = result.setdefault(sku_id, {})
        kinds[key] = kinds.get(key, 0)+1
    return {sku_id: [{'key': k, 'label': KINDS[k][0], 'tone': KINDS[k][1], 'count': n} for k, n in sorted(kinds.items(), key=lambda x: list(KINDS).index(x[0]))]
            for sku_id, kinds in result.items()}


def create_for_product(db, user, sku, title, role, priority, due_days):
    """A task a person sets about one product: the product page and the queue both show it.
    Product people hand work to any role (designer, buyer); others set tasks for their own role."""
    from fastapi import HTTPException
    from ..security import permissions
    from .audit import log
    from .task_transitions import record_created
    if role not in ROLES: raise HTTPException(422, 'Неизвестная роль')
    if not effective_roles(user) & {'head', 'admin'} and 'catalog.write' not in permissions(user) and role not in effective_roles(user):
        raise HTTPException(403, 'Можно поставить задачу только своей роли')
    task = Task(tenant_id=user['tenant_id'], title=title, role=role, priority=priority, source='manual', object_ref=sku.id,
                due_at=now()+timedelta(days=due_days))
    db.add(task)
    record_created(db, task, mode='manual', source_kind='task.manual_creation', actor=user.get('id') or None)
    log(db, user, 'task.created', {'id': task.id, 'title': task.title, 'role': role, 'sku_id': sku.id})
    return task


def num(value):
    return f'{float(value):,.1f}'.replace(',', ' ').replace('.', ',').removesuffix(',0')


def context(db, user, task):
    """Why the task exists, from the same data the rule read: facts, a quote and a list.
    Each source is shown only to roles that may read it."""
    from ..security import permissions
    allowed, source, ref = permissions(user), task.source, task.object_ref or ''
    facts, quote, title, lines = [], None, None, []
    if source == 'recurring':
        from ..workspace_v2_models import WorkspaceTaskSchedule as Schedule
        from .recurring_v2 import described
        s = db.scalar(select(Schedule).where(Schedule.tenant_id == user['tenant_id'], Schedule.id == ref.split(':')[-1]))
        if s:
            facts = [('Повторяется', described(s) if s.active else 'остановлено')]
            if s.active: facts.append(('Следующая', f'{s.next_on:%d.%m.%Y}'))
    elif source == 'process':
        from .processes_v2 import context as process_context
        facts, quote = process_context(db, user, task)
    elif source in ('v2.s2', 'v2.s3') and 'sales.read' in allowed:
        from . import signals_v2
        s = signals_v2.overview(db, user)
        if source == 'v2.s2':
            row = next((r for r in s['stockouts'] if r.get('task_id') == task.id), None)
            if row:
                facts = [('Площадка', 'Wildberries' if row['provider'] == 'wb' else 'Ozon'), ('Остаток на складах площадки', f'{row["available"]} шт.'),
                         ('Продавалось', f'≈ {num(row["daily"])} шт. в день')]
                if row.get('deficit_regions'): title, lines = 'Нет в регионах', row['deficit_regions']
        else:
            row = next((r for r in s['drops'] if r['id'] == ref), None)
            if row:
                facts = [('За неделю', f'{row["after"]} шт.'), ('Обычно', f'{num(row["before"])} шт.'), ('Изменение', f'{"−" if row["percent"] < 0 else "+"}{abs(row["percent"])} %')]
                facts += [('Wildberries' if c['provider'] == 'wb' else 'Ozon', f'{c["after"]} шт. вместо {num(c["before"])}') for c in row['channels']]
                title, lines = 'Возможные причины', row.get('causes') or ['В загруженных данных явной причины нет: остатки и цена в порядке. Проверьте рекламу, позиции в поиске и карточку.']
    elif source == 'v2.s5' and 'sales.read' in allowed:
        from . import ads_v2
        row = next((r for r in ads_v2.overview(db, user)['items'] if r['id'] == ref or 'wb:'+','.join(r['nm_ids']) == ref), None)
        if row:
            facts = [('Расход за неделю', f'{num(row["spend"])} ₽'), ('ДРР', f'{num(row["drr"])} %' if row['drr'] else '—'), ('Заказы с рекламы', str(row['orders'])),
                     ('Показы', str(row['views'])), ('Клики', str(row['clicks']))]
            title, lines = 'Кампании', row['campaigns']
    elif source == 'v2.s6' and 'reviews.read' in allowed:
        review = db.scalar(select(Review).where(Review.tenant_id == user['tenant_id'], Review.id == ref))
        if review:
            facts = [('Оценка', f'{review.rating} из 5 ★'), ('Площадка', review.channel), ('Загружен', utc(review.created_at).astimezone(ZONE).strftime('%d.%m.%Y'))]
            if review.safety_flag: facts.append(('Внимание', 'безопасность продукта — передать в контроль качества'))
            quote = review.text or 'Без текста'
    elif source == 'v2.s7' and 'reviews.read' in allowed:
        from . import review_insights_v2
        data = review_insights_v2.overview(db, user)
        row = next((r for r in data['products'] if r['id'] == ref), None)
        if row:
            names = {t['code']: t['title'] for t in data['themes']}
            facts = [('Оценка за 30 дней', f'{num(row["average"])} ★'), ('Было', f'{num(row["before"])} ★'), ('Отзывов', str(row['reviews']))]
            title, lines = 'На что жалуются', [f'{names.get(k, k)} — {n}' for k, n in sorted(row['themes'].items(), key=lambda x: -x[1])]
    elif source == 'v2.s15' and 'reviews.read' in allowed:
        from . import questions_v2
        row = next((r for r in questions_v2.overview(db, user)['waiting'] if r['id'] == ref), None)
        if row:
            facts = [('Товар', row['name']), ('Ждёт ответа', f'{row["hours"]} ч' if row['hours'] is not None else '—')]
            quote = row['text']
            if row.get('suggestion'): title, lines = 'Черновик ответа', [row['suggestion']]
    elif source in ('v2.s9', 'v2.content') and 'content.read' in allowed:
        from . import content_v2
        cards = content_v2.audit(db, user)['items']
        card = next((c for c in cards if ref in (c['ref'], c['task_ref'])), None)
        if card is None:
            legacy = [c for c in cards if ref in (c.get('legacy_ref'), c.get('legacy_task_ref'))]
            if len(legacy) == 1: card = legacy[0]
            elif len(legacy) > 1:
                title, lines = 'Уточните кабинет карточки', ['Старый идентификатор совпадает в нескольких кабинетах. Сверьте задачу с карточками товара перед исправлением.']
        if card:
            facts = [('Площадка', 'Wildberries' if card['provider'] == 'wb' else 'Ozon'), ('Карточка', card['external_id']), ('Фото', str(card['photos']))]
            if card.get('account'): facts.append(('Кабинет', card['account']))
            title, lines = 'Что не так', [i['title']+(f': {i["detail"]}' if i['detail'] else '') for i in card['issues'] if i['level'] != 'info'] or ['Ошибок в последней загрузке нет — задача закроется сама']
    if not (facts or quote or lines): return None
    return {'facts': [{'label': k, 'value': v} for k, v in facts], 'quote': quote, 'title': title, 'lines': lines}
