"""How each task rule works: its tasks now and over the last 30 days.

For every rule of the catalog: whether it is on, its priority and deadline
in working days, open tasks (overdue, high priority, with nobody assigned),
tasks set and closed over 30 days, and who closed them — the rule itself
when the case went away, or a person. Hints:
- off — the rule sets no tasks (a rule added later stays off until someone
  turns it on in automation settings);
- jumpy — half or more of the tasks closed over 30 days closed by themselves
  within a day (from 10 closed): the case comes and goes, and people get
  tasks they never get to; a stricter threshold may help. Mass closings —
  20 or more tasks of a rule closed by it within one hour (a first load, a
  fixed connection, a changed rule) — are counted apart, not as jumps;
- stuck — half or more of the open tasks are overdue (from 3): nobody works
  on them, or the deadline does not fit the work.
Each rule also says how many employees with a login have its role (its tasks
go to them) and, from its last run, how many cases it did not set again
because a person had just closed their task.
Read-only.
"""
from datetime import timedelta
from statistics import median
from sqlalchemy import select
from . import calc_settings
from ..models import Task, now
from ..security import ROLES
from ..task_transition_models import TaskTransitionFact as Transition
from ..workspace_v2_models import WorkspaceSignalRule as Rule
from .sla import utc
from .workspace_signals import CATALOG, source_of, owners

CLOSED = ('done', 'cancelled')


def report(db, user):
    days = calc_settings.get(db, user['tenant_id'], 'tasks.rules_days')
    min_closed = calc_settings.get(db, user['tenant_id'], 'tasks.min_closed')
    min_open = calc_settings.get(db, user['tenant_id'], 'tasks.min_open')
    mass_threshold = calc_settings.get(db, user['tenant_id'], 'tasks.mass')
    tenant, at = user['tenant_id'], now()
    since = at-timedelta(days=days)
    saved = {r.code: r for r in db.scalars(select(Rule).where(Rule.tenant_id == tenant))}
    sources = {source_of(code): code for code in CATALOG}
    people, _ = owners(db, tenant)
    tasks = {t.id: t for t in db.scalars(select(Task).where(Task.tenant_id == tenant, Task.source.in_(sources),
                                                            (Task.status.not_in(CLOSED)) | (Task.updated_at >= since) | (Task.created_at >= since)))}
    closes, hours_of = {}, {}
    for f in db.scalars(select(Transition).where(Transition.tenant_id == tenant, Transition.to_status.in_(CLOSED),
                                                 Transition.event_at >= since, Transition.task_id.in_(tasks))):
        closes[f.task_id] = f
        if f.mode == 'domain_condition':
            key = (tasks[f.task_id].source, utc(f.event_at).replace(minute=0, second=0, microsecond=0))
            hours_of[key] = hours_of.get(key, 0)+1
    mass = {k for k, n in hours_of.items() if n >= mass_threshold}
    rows = {code: {'open': 0, 'overdue': 0, 'high': 0, 'unassigned': 0, 'created': 0, 'closed': 0, 'by_rule': 0, 'by_people': 0,
                   'within_day': 0, 'mass': 0, 'hours': []} for code in CATALOG}
    for t in tasks.values():
        r = rows[sources[t.source]]
        if utc(t.created_at) >= since: r['created'] += 1
        if t.status not in CLOSED:
            r['open'] += 1
            r['overdue'] += t.due_at is not None and utc(t.due_at) < at
            r['high'] += t.priority == 'high'
            r['unassigned'] += t.assignee_id is None
        f = closes.get(t.id)
        if f and f.mode == 'domain_condition' and (t.source, utc(f.event_at).replace(minute=0, second=0, microsecond=0)) in mass:
            r['mass'] += 1
        elif f:
            r['closed'] += 1
            hours = (utc(f.event_at)-utc(t.created_at)).total_seconds()/3600
            r['hours'].append(hours)
            if f.mode == 'domain_condition':
                r['by_rule'] += 1; r['within_day'] += hours < 24
            else: r['by_people'] += 1
    items = []
    for code, d in CATALOG.items():
        r, rule = rows[code], saved.get(code)
        mode = rule.mode if rule else 'disabled'
        hints = []
        if mode == 'disabled': hints.append('off')
        if r['closed'] >= min_closed and r['within_day']*2 >= r['closed']: hints.append('jumpy')
        if r['open'] >= min_open and r['overdue']*2 >= r['open']: hints.append('stuck')
        hours = r.pop('hours')
        items.append({'code': code, 'name': d['name'], 'role': d['role'], 'role_name': ROLES.get(d['role'], d['role']), 'mode': mode,
                      'priority': d.get('priority', 'high'), 'days': d.get('days', 1), 'source': source_of(code),
                      'last_run_at': rule.last_run_at.isoformat() if rule and rule.last_run_at else None,
                      'signals': (rule.last_result or {}).get('signals') if rule else None,
                      'held': (rule.last_result or {}).get('held', 0) if rule else 0,
                      'owners': sum(d['role'] in (p.roles or []) for p in people),
                      'median_hours': round(median(hours), 1) if hours else None, 'hints': hints, **r})
    order = {'stuck': 0, 'jumpy': 1, 'off': 2}
    items.sort(key=lambda i: (min([order[h] for h in i['hints']] or [3]), -i['open'], -i['created'], i['code']))
    total = {k: sum(i[k] for i in items) for k in ('open', 'overdue', 'high', 'unassigned', 'created', 'closed', 'by_rule', 'by_people')}
    return {'people': len(people), 'days': days, 'min_closed': min_closed, 'min_open': min_open, 'mass': mass_threshold, 'total': total, 'off': sum('off' in i['hints'] for i in items), 'items': items}
