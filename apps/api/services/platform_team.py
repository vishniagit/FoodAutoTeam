"""Team screens reuse core ACL, processes, knowledge and chat writers. No I/O."""
from collections import defaultdict
from datetime import timedelta
import re
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Task, now
from ..workspace_models import Employee
from ..chat_models import GroupChat, ChatEvent
from ..discussion_models import DiscussionMessage
from ..security import ROLES, permissions, effective_roles
from . import group_chats, processes_v2
from .people_v2 import role_view
from .sla import utc
from .task_visibility import query_visible_tasks


def people(db, user, week, workload=False):
    at = now()
    week = week - timedelta(days=week.weekday())
    tasks = list(db.scalars(query_visible_tasks(user).where(Task.status.not_in(('done', 'cancelled'))))) if 'tasks.read' in permissions(user) else []
    if workload and not effective_roles(user) & {'head', 'admin'}:
        own = select(Employee.id).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id'])
        tasks = [t for t in tasks if t.assignee_id in set(db.scalars(own))]
    by_person = defaultdict(list)
    for task in tasks:
        by_person[task.assignee_id].append(task)
    from .role_policies import stored, role_seed, role_rights
    from .people_v2 import AREAS
    policies = stored(db, user['tenant_id']) if not user.get('demo') else {}
    labels = {**ROLES, **{code: row['label'] for code, row in policies.items()}}
    from ..models import TaskApproval
    from ..task_transition_models import TaskTransitionFact
    from .workload_v2 import median
    closed = list(db.scalars(query_visible_tasks(user).where(Task.status == 'done')))
    done_ids = set(db.scalars(select(TaskTransitionFact.task_id).where(TaskTransitionFact.tenant_id == user['tenant_id'],
        TaskTransitionFact.to_status == 'done', TaskTransitionFact.event_at >= at-timedelta(days=7), TaskTransitionFact.event_at <= at)))
    approvals = list(db.scalars(select(TaskApproval).where(TaskApproval.tenant_id == user['tenant_id'], TaskApproval.status == 'pending',
        TaskApproval.task_id.in_(query_visible_tasks(user).with_only_columns(Task.id)))))
    items = []
    for employee in db.scalars(select(Employee).where(Employee.tenant_id == user['tenant_id']).order_by(Employee.active.desc(), Employee.name, Employee.id)):
        if workload and not effective_roles(user) & {'head', 'admin'} and employee.subject != user['id']: continue
        mine = by_person[employee.id]
        items.append({'id': employee.id, 'name': employee.name, 'version': employee.version, 'can_assign_roles': 'team.write' in permissions(user) and 'admin' in effective_roles(user) and not user.get('demo') and bool(employee.subject and employee.subject.startswith('local:')), 'roles': employee.roles, 'effective_roles': sorted({role_seed(code, policies)['base_role'] for code in employee.roles}),
            'role_names': [labels.get(r, r) for r in employee.roles], 'active': employee.active,
            'is_self': employee.subject == user['id'], 'linked': bool(employee.subject),
            'responsibilities': sorted({label for role in employee.roles for right, label in AREAS.items() if right in role_rights(role_seed(role, policies))}),
            'done_7d': sum(t.assignee_id == employee.id and t.id in done_ids for t in closed),
            'awaiting_decision': sum(bool(employee.subject) and (a.approver_user_id == employee.subject or a.approver_role in {role_seed(code, policies)['base_role'] for code in employee.roles}) for a in approvals),
            'open_tasks': len(mine), 'overdue': sum(bool(t.due_at and utc(t.due_at) < at) for t in mine),
            'weeks': [{'start': week+timedelta(weeks=i), 'tasks': sum(bool(t.due_at and
                week+timedelta(weeks=i) <= (utc(t.due_at)+timedelta(hours=3)).date() < week+timedelta(weeks=i+1)) for t in mine)} for i in range(4)]})
    from . import attention_rules, dd2_attention
    marker = dd2_attention.task_marker(db, user, attention_rules.read(db, user)) if tasks else None
    attention_by_person = {key: dd2_attention.strongest(
        marker({'status': task.status, 'due_at': task.due_at}) for task in values)
        for key, values in by_person.items() if values}
    for person in items:
        person['attention'] = attention_by_person.get(person['id'])
    team_median = median([p['open_tasks'] for p in items if p['active']])
    for person in items:
        person['team_median'] = team_median
        person['load_ratio'] = round(person['open_tasks']/team_median, 2) if team_median else None
    # Employee has no salary columns. Never join cash entries to profiles, even
    # for head/admin: payroll remains in finance behind cash_payroll_grants.
    return {'items': items, 'attention': dd2_attention.strongest(attention_by_person.values()), 'as_of': at, 'week': week, 'unassigned': len(by_person[None]), 'open_tasks': len(tasks),
        'overdue': sum(bool(t.due_at and utc(t.due_at) < at) for t in tasks),
        'scope': 'visible_tasks', 'reason': None if items else 'Состав команды ещё не заполнен'}


def knowledge_rows(db, user, q=''):
    from ..domains.knowledge import readable_rows, document_data, version_data
    from .knowledge import search
    pairs = [(d, v) for d, v in readable_rows(db, user) if not d.archived]
    if q:
        matches = {r['document_id'] for r in search(pairs, q, 30)}
        pairs = [(d, v) for d, v in pairs if d.id in matches]
    return [{'document': document_data(d, v), 'content': version_data(v)} for d, v in pairs]


def processes(db, user):
    data = processes_v2.listing(db, user)
    visible_ids = set(db.scalars(query_visible_tasks(user).with_only_columns(Task.id))) if 'tasks.read' in permissions(user) else set()
    docs = {r['document']['code'] for r in knowledge_rows(db, user)}
    data['docs'] = [d for d in data['docs'] if d['code'] in docs]
    for process in data['items']:
        process['steps'] = [{**s, 'doc_title': s.get('doc_title') if s.get('doc') in docs else None} for s in process['steps']]
        for run in [*process['running'], *process['finished']]:
            for step in run['steps']:
                if step['task_id'] not in visible_ids:
                    step.update(task_id=None, task_version=None, responsible_name=None, result=None, result_history=[], can_record_result=False)
    return data


REFERENCE = re.compile(r'\[([^\]\n]{1,200})\]\((employee:|/tasks/|/products/)([A-Za-z0-9_:-]{1,100})\)')


def validate_references(db, user, text, chat=None):
    from ..domains.discussions import visible_object
    for _, kind, identity in REFERENCE.findall(text):
        if kind == 'employee:':
            row = db.scalar(select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.id == identity, Employee.active.is_(True)))
            if row is None or (chat is not None and not group_chats.membership(db, user, chat, identity)):
                raise HTTPException(422, 'Упомянуть можно активного участника обсуждения')
        else:
            visible_object(db, user, 'task' if kind == '/tasks/' else 'product', identity)


def live_events(db, user, since):
    """Identifiers only. Recheck membership and object ACL for each SSE poll."""
    result = []
    if 'team.read' not in permissions(user):
        return result
    try:
        person = group_chats.person(db, user)
    except HTTPException:
        person = None
    if person is not None and 'tasks.read' in permissions(user):
        for event in db.scalars(select(ChatEvent).join(GroupChat, (GroupChat.id == ChatEvent.chat_id) &
                (GroupChat.tenant_id == ChatEvent.tenant_id)).where(group_chats.visible(user, person.id),
                ChatEvent.tenant_id == user['tenant_id'], ChatEvent.created_at >= since).order_by(ChatEvent.created_at, ChatEvent.id)):
            result.append(('chat_changed', event.id, str(event.seq), {'chat_id': event.chat_id, 'seq': event.seq}))
    from ..domains.discussions import visible_object
    for message in db.scalars(select(DiscussionMessage).where(DiscussionMessage.tenant_id == user['tenant_id'],
            DiscussionMessage.created_at >= since).order_by(DiscussionMessage.created_at, DiscussionMessage.id)):
        try:
            visible_object(db, user, message.object_type, message.object_id)
        except HTTPException:
            continue
        result.append(('discussion_changed', message.id, str(message.created_at), {'kind': message.object_type, 'id': message.object_id}))
    return result
