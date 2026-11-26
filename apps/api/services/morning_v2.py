"""Morning digest per role, built from the same morning brief as «Мой день»:
yesterday's sales, what needs attention and the role's task queue. Plain text
ready for a messenger; nothing is sent until a notification channel is chosen."""
from decimal import Decimal
from zoneinfo import ZoneInfo
from sqlalchemy import select
from . import calc_settings
from ..models import Task, now
from ..security import ROLES
from .task_visibility import query_visible_tasks
from .sla import utc
from .promos_v2 import short

ZONE = ZoneInfo('Europe/Moscow')
ACTIVE = ('open', 'in_progress', 'waiting')
# Signals each role acts on; roles not listed get everything their permissions show.
FOCUS = {'marketplace_manager': {'stockouts', 'own_stock', 'price_index', 'ads', 'drops', 'questions', 'rating', 'one_region'},
         'product_manager': {'drops', 'growth', 'rating', 'questions', 'price_index'},
         'buyer': {'stockouts', 'own_stock', 'growth'},
         'viewer': set()}
TITLE = 110


def rub(value):
    return f'{int(Decimal(value)):,}'.replace(',', ' ')+' ₽'


def actor(tenant, role):
    return {'id': 'internal-role-digest', 'tenant_id': tenant, 'roles': [role]}


def sales_line(p):
    text = f'{p["name"]}: {rub(p["revenue"])}, {p["units"]} шт.'
    if Decimal(p['usual_revenue']) > 0:
        change = round((Decimal(p['revenue'])/Decimal(p['usual_revenue'])-1)*100)
        text += f' (обычно {rub(p["usual_revenue"])}, {"+" if change > 0 else "−" if change < 0 else ""}{abs(change)} %)'
    if not p['complete']:
        text += ' — данные за день ещё загружаются'
    return text


def tasks(db, user, role, at):
    rows = list(db.scalars(query_visible_tasks(user).where(Task.status.in_(ACTIVE)).order_by(Task.due_at, Task.id)))
    if role not in ('head', 'admin'):
        rows = [t for t in rows if t.role == role]
    overdue = [t for t in rows if t.due_at and utc(t.due_at) < at]
    end_of_day = at.astimezone(ZONE).replace(hour=23, minute=59, second=59)
    today = [t for t in rows if t.due_at and at <= utc(t.due_at) <= end_of_day]
    show = (overdue or today)[:calc_settings.get(db, user['tenant_id'], 'myday.shown_tasks')]
    return {'open': len(rows), 'overdue': len(overdue), 'today': len(today),
            'items': [{'id': t.id, 'title': short(t.title, TITLE), 'overdue': utc(t.due_at) < at, 'href': f'/tasks/{t.id}'} for t in show]}


def digest(db, tenant, role, people=0):
    from . import brief_v2
    user, at = actor(tenant, role), now()
    b = brief_v2.brief(db, user)
    focus = FOCUS.get(role)
    attention = [a for a in b['attention'] if focus is None or a['key'] in focus]
    queue = tasks(db, user, role, utc(at))
    day = b['day']
    lines = [f'Утренняя сводка · {ROLES[role]}']
    if day:
        lines += ['', f'Вчера, {day[8:10]}.{day[5:7]}:'] + [f'• {sales_line(p)}' for p in b['providers']]
    if attention:
        lines += ['', 'Требует внимания:'] + [f'• {a["title"]} — {a["note"]}' for a in attention]
    lines += ['', f'Задачи{"" if role in ("head", "admin") else " роли"}: открыто {queue["open"]}, просрочено {queue["overdue"]}, срок сегодня {queue["today"]}']
    lines += [f'• {"Просрочено" if t["overdue"] else "Сегодня"}: {t["title"]}' for t in queue['items']]
    if not attention and not queue['open']:
        lines += ['', 'Срочного нет.']
    return {'role': role, 'role_name': ROLES[role], 'people': people, 'day': day,
            'sales': b['providers'], 'attention': attention, 'tasks': queue, 'text': '\n'.join(lines)}


def overview(db, user, roles):
    from ..workspace_models import Employee
    tenant = user['tenant_id']
    staff = list(db.scalars(select(Employee).where(Employee.tenant_id == tenant, Employee.active.is_(True))))
    return {'items': [digest(db, tenant, role, sum(1 for e in staff if role in (e.roles or []))) for role in roles],
            'channel': None, 'generated_at': now().isoformat()}
