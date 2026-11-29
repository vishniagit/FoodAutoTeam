"""Team workload from tasks and their transition log: what each role has
open and overdue, how much arrives and closes per day, how fast it closes
and whether a person or the rule closed it."""
from datetime import timedelta
from statistics import median as sample_median
from sqlalchemy import select
from . import calc_settings
from ..models import now
from ..security import ROLES
from ..task_transition_models import TaskTransitionFact as Transition
from .task_visibility import query_visible_tasks
from .sla import utc
from .marketplace_reports import today as moscow_today

TERMINAL = ('done', 'cancelled')
SOURCES = {'integration.connection_request': 'Подключение потока данных', 'manual': 'Поставлены вручную', 'marketplace_mapping': 'Сопоставить товар площадки', 'marketplace_sync': 'Ошибка загрузки данных',
           'marketplace_stockout': 'Нет в наличии (прежняя версия)', 'marketplace_costs': 'Подтвердить себестоимость', 'marketplace_finance': 'Проверить финансы площадки',
           'v2.price': 'Изменить цену', 'v2.content': 'Исправить карточку', 'sales.decision': 'Решения по продажам', 'purchase_order_approve': 'Согласовать заказ поставщику', 'recurring': 'Повторяющаяся задача', 'process': 'Шаг процесса'}


def source_name(source):
    if source.startswith('lifecycle_'): return 'Контроль работы команды'
    if source.startswith('development_review_'): return 'Оценка результатов запуска'
    if source.startswith('development_'): return 'Разработка нового продукта'
    if source.startswith('v2.s') and source[4:].isdigit():
        from .workspace_signals import CATALOG
        code = 'S'+source[4:]
        return f'{code} · {CATALOG[code]["name"]}' if code in CATALOG else code
    return SOURCES.get(source, source)


def median(values):
    return round(sample_median(values), 1) if values else None


def overview(db, user):
    period_days = calc_settings.get(db, user['tenant_id'], 'tasks.workload_days')
    current, today = now(), moscow_today()
    since = current-timedelta(days=period_days)
    tasks = {t.id: t for t in db.scalars(query_visible_tasks(user))}
    created, closed = {}, {}
    for f in db.scalars(select(Transition).where(Transition.tenant_id == user['tenant_id'], Transition.task_id.in_(list(tasks) or [''])).order_by(Transition.event_at)):
        if f.kind == 'created': created[f.task_id] = utc(f.event_at)
        elif f.to_status in TERMINAL: closed[f.task_id] = (utc(f.event_at), f.mode == 'manual')
        elif f.task_id in closed: closed.pop(f.task_id)  # reopened
    def blank(): return {'open': 0, 'overdue': 0, 'oldest_days': None, 'created': 0, 'closed_by_people': 0, 'closed_auto': 0, 'hours': []}
    roles, sources, overdue = {}, {}, []
    days = {str(today-timedelta(days=i)): {'day': str(today-timedelta(days=i)), 'created': 0, 'closed': 0} for i in range(period_days-1, -1, -1)}
    for t in tasks.values():
        r, s = roles.setdefault(t.role, blank()), sources.setdefault(t.source, blank())
        start = created.get(t.id) or utc(t.created_at)
        if t.status not in TERMINAL:
            age = (current-start).days
            late = bool(t.due_at and utc(t.due_at) < current)
            for b in (r, s):
                b['open'] += 1; b['overdue'] += late
                b['oldest_days'] = max(b['oldest_days'] or 0, age)
            if late: overdue.append({'id': t.id, 'title': t.title, 'role': t.role, 'role_name': ROLES.get(t.role, t.role),
                                     'days': (current-utc(t.due_at)).days, 'due_at': t.due_at})
        if start >= since:
            for b in (r, s): b['created'] += 1
            day = str((start+timedelta(hours=3)).date())
            if day in days: days[day]['created'] += 1
        if t.id in closed and t.status in TERMINAL:
            at, person = closed[t.id]
            if at >= since:
                for b in (r, s):
                    b['closed_by_people' if person else 'closed_auto'] += 1
                    b['hours'].append((at-start).total_seconds()/3600)
                day = str((at+timedelta(hours=3)).date())
                if day in days: days[day]['closed'] += 1
    def finish(key, name, b):
        hours = b.pop('hours')
        return {'key': key, 'name': name, **b, 'median_hours': median(hours)}
    role_list = [finish(k, ROLES.get(k, k), b) for k, b in roles.items() if any(b[key] for key in ('open','created','closed_by_people','closed_auto'))]
    role_list.sort(key=lambda r: (-r['overdue'], -r['open'], r['name']))
    source_list = [finish(k, source_name(k), b) for k, b in sources.items() if any(b[key] for key in ('open','created','closed_by_people','closed_auto'))]
    source_list.sort(key=lambda s: (-s['created'], -s['open']))
    overdue.sort(key=lambda o: -o['days'])
    total = {k: sum(r[k] for r in role_list) for k in ('open', 'overdue', 'created', 'closed_by_people', 'closed_auto')}
    return {'days': period_days, 'roles': role_list, 'sources': source_list, 'daily': list(days.values()), 'overdue': overdue[:15], 'total': total}
