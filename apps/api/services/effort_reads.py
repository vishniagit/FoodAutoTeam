"""SQL projections of historical effort facts; no labour saving attribution."""
from ..security import effective_roles
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from sqlalchemy import Integer, Numeric, String, and_, case, cast, func, literal, select
from sqlalchemy.dialects.postgresql import JSONB
from ..effort_models import EffortBaseline, TaskEffort as Entry
from ..models import Task
from ..security import permissions
from .crm_reads import money_sum
from .effort import BASIS
from .employee_references import referenced_employees
from .task_access import can_work
from .task_visibility import task_predicates

SNAPSHOT_BYTES = 32768
TASK_FIELDS = ('id', 'title', 'role', 'type_code', 'source', 'status', 'assignee_id', 'version', 'created_at')
BASE_FIELDS = ('id', 'type_code', 'role', 'period_start', 'period_end', 'minutes_per_task', 'sample_tasks', 'enabled', 'version', 'created_at', 'updated_at')
ENTRY_FIELDS = ('id', 'task_id', 'operation_key', 'actor', 'role', 'type_code', 'worked_on', 'minutes', 'final_for_task', 'status', 'version', 'created_at', 'updated_at')


def manager(user):
    return bool(effective_roles(user) & {'head', 'admin'})


def entry_predicates(user, start=None, end=None, status='active'):
    predicates = [Entry.tenant_id == user['tenant_id']]
    if not manager(user): predicates.append(Entry.actor == user['id'])
    if status != 'all': predicates.append(Entry.status == status)
    if start: predicates.append(Entry.worked_on >= start)
    if end: predicates.append(Entry.worked_on <= end)
    return predicates


def tasks_query(user):
    return select(*(getattr(Task, field) for field in TASK_FIELDS)).where(*task_predicates(user))


def present_tasks(db, user, rows):
    people = referenced_employees(db, user['tenant_id'], (row['assignee_id'] for row in rows))
    result = []
    for row in rows:
        employee = people.get(row['assignee_id'])
        if employee and (not isinstance(employee.roles, list) or not all(isinstance(role, str) for role in employee.roles)):
            employee = None
        result.append({**row, 'assignee_name':employee.name if employee else None,
            'can_work':can_work(db, Task(role=row['role'], assignee_id=row['assignee_id']), user, employee=employee)})
    return result


def baseline_query(user, exact=False):
    query = select(*(getattr(EffortBaseline, field) for field in BASE_FIELDS)).where(EffortBaseline.tenant_id == user['tenant_id'])
    if exact: query=query.add_columns(func.substr(EffortBaseline.source_note,1,2001).label('source_note'))
    if not manager(user): query = query.where(EffortBaseline.role.in_(effective_roles(user)))
    return query


def json_bytes(db, expression):
    text = cast(expression, String)
    if db.get_bind().dialect.name == 'postgresql': return func.octet_length(text)
    from sqlalchemy import LargeBinary
    return func.length(cast(text, LargeBinary))


def measurements_query(db, user, start=None, end=None, status='active', exact=False):
    query = select(*(getattr(Entry, field) for field in ENTRY_FIELDS),
        func.substr(Entry.task_snapshot['title'].as_string(), 1, 1001).label('frozen_task_title'),
        Task.title.label('current_task_title'), Task.id.label('visible_task_id')).outerjoin(Task,
        and_(Task.id == Entry.task_id, *task_predicates(user))).where(*entry_predicates(user, start, end, status))
    if exact:
        query = query.add_columns(func.substr(Entry.source_note, 1, 2001).label('source_note'),
            func.substr(Entry.void_reason, 1, 2001).label('void_reason'),
            case((json_bytes(db, Entry.baseline_snapshot) <= SNAPSHOT_BYTES, Entry.baseline_snapshot), else_=None).label('baseline_snapshot'),
            (json_bytes(db, Entry.baseline_snapshot) > SNAPSHOT_BYTES).label('baseline_limited'))
    return query


def present_measurement(row, user):
    item = dict(row)
    title = item.pop('frozen_task_title')
    item['frozen_task_title'] = title if isinstance(title, str) and len(title) <= 1000 else None
    item['task_visibility'] = 'visible' if item.pop('visible_task_id') else 'not_visible_or_unavailable'
    item['minutes'] = format(item['minutes'], '.2f')
    item['can_void'] = 'tasks.write' in permissions(user) and item['status'] == 'active' and (manager(user) or item['actor'] == user['id'])
    item['basis'] = BASIS
    if 'baseline_limited' in item:
        limited = item.pop('baseline_limited')
        valid = all(isinstance(item[key], str) and len(item[key]) <= 2000 for key in ('source_note', 'void_reason'))
        baseline=item['baseline_snapshot']
        valid=valid and (baseline is None or (isinstance(baseline,dict) and baseline.get('basis')==BASIS and
            _valid_minutes(baseline.get('minutes_per_task')) and _valid_date(baseline.get('period_end'))))
        item['source_state'] = 'source_limit_exceeded' if limited else 'available' if valid else 'invalid_source'
        if not valid: item['source_note'] = item['void_reason'] = item['baseline_snapshot'] = None
        elif isinstance(baseline,dict):item['baseline_snapshot']={key:baseline[key] for key in (*BASE_FIELDS,'source_note','basis') if key in baseline}
    return item


def _canonical(value):
    if value is None: return 'null'
    try: return json.dumps(json.loads(value), sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)
    except (ValueError, TypeError): return None


def _valid_date(value):
    if not isinstance(value, str): return 0
    try: return int(date.fromisoformat(value).isoformat() == value)
    except ValueError: return 0


def _valid_minutes(value):
    try:
        amount = Decimal(str(value))
        return int(amount.is_finite() and 0 < amount <= 100000 and amount.as_tuple().exponent >= -2)
    except (InvalidOperation, ValueError, TypeError): return 0


def valid_date(db, value):
    if db.get_bind().dialect.name == 'sqlite': return func.slim_effort_date_valid(value) == 1
    shaped = value.op('~')(r'^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$')
    year = case((shaped, cast(func.substr(value, 1, 4), Integer)), else_=0)
    month = case((shaped, cast(func.substr(value, 6, 2), Integer)), else_=0)
    day = case((shaped, cast(func.substr(value, 9, 2), Integer)), else_=0)
    leap = and_(year % 4 == 0, (year % 100 != 0) | (year % 400 == 0))
    days = case((month == 2, case((leap, 29), else_=28)), (month.in_((4, 6, 9, 11)), 30), else_=31)
    return and_(shaped, year >= 1, day <= days)


def comparison_query(db, user, start=None, end=None):
    """One row per measured task. Completeness considers ALL active tenant entries."""
    sqlite = db.get_bind().dialect.name == 'sqlite'
    if sqlite:
        connection = db.connection().connection.driver_connection
        connection.create_function('slim_effort_canonical', 1, _canonical, deterministic=True)
        connection.create_function('slim_effort_date_valid', 1, _valid_date, deterministic=True)
        connection.create_function('slim_effort_minutes_valid', 1, _valid_minutes, deterministic=True)
    bounded = case((json_bytes(db, Entry.baseline_snapshot) <= SNAPSHOT_BYTES, Entry.baseline_snapshot), else_=None)
    normalized = func.slim_effort_canonical(cast(bounded, String)) if sqlite else cast(bounded, JSONB)
    selected = select(*[getattr(Entry, field) for field in ('id','task_id','minutes','role','type_code','worked_on','final_for_task','created_at')],
        func.substr(Entry.task_snapshot['title'].as_string(),1,1001).label('frozen_title'),
        bounded.label('baseline_snapshot'), normalized.label('normalized_snapshot'),
        case((json_bytes(db, Entry.baseline_snapshot) > SNAPSHOT_BYTES, 1), else_=0).label('source_limited'),
        func.row_number().over(partition_by=Entry.task_id, order_by=(Entry.created_at, Entry.id)).label('position')).where(
            *entry_predicates(user, start, end)).cte('effort_selected')
    grouped = select(selected.c.task_id, func.count().label('operations'), money_sum(db, selected.c.minutes).label('actual_minutes'),
        func.min(selected.c.worked_on).label('first_worked_on'), func.max(case((selected.c.final_for_task.is_(True),1),else_=0)).label('final_confirmed'),
        func.count(func.distinct(selected.c.role)).label('role_variants'), func.count(func.distinct(selected.c.type_code)).label('type_variants'),
        func.count(func.distinct(selected.c.normalized_snapshot)).label('baseline_variants'),
        func.sum(selected.c.source_limited).label('limited_sources')).group_by(selected.c.task_id).cte('effort_groups')
    first = select(selected.c.task_id, selected.c.role, selected.c.type_code, selected.c.baseline_snapshot,
        selected.c.frozen_title, selected.c.created_at, selected.c.id.label('first_id')).where(selected.c.position == 1).cte('effort_first')
    all_counts = select(Entry.task_id, func.count().label('all_operations')).where(Entry.tenant_id == user['tenant_id'],
        Entry.status == 'active').group_by(Entry.task_id).cte('effort_all_counts')
    expected_text = first.c.baseline_snapshot['minutes_per_task'].as_string()
    ended = first.c.baseline_snapshot['period_end'].as_string()
    if sqlite:
        valid_amount = func.slim_effort_minutes_valid(expected_text) == 1
    else:
        valid_amount = expected_text.op('~')(r'^[+]?[0-9]{1,6}([.][0-9]{1,2})?$')
    expected = case((valid_amount, cast(expected_text, Numeric(10,2))), else_=None)
    complete = and_(Task.status == 'done', grouped.c.final_confirmed == 1)
    consistent = and_(grouped.c.role_variants == 1, grouped.c.type_variants == 1, grouped.c.baseline_variants == 1,
        grouped.c.limited_sources == 0, grouped.c.operations == all_counts.c.all_operations)
    first_day = cast(grouped.c.first_worked_on, String) if sqlite else func.to_char(grouped.c.first_worked_on,'YYYY-MM-DD')
    comparable = and_(complete, consistent, first.c.baseline_snapshot['basis'].as_string() == BASIS,
        valid_date(db, ended), ended < first_day, expected > 0, expected <= 100000)
    missing = first.c.baseline_snapshot.is_(None) | (first.c.baseline_snapshot['basis'].as_string().is_(None))
    visible = literal(True) if effective_roles(user) & {'head','admin','viewer'} else Task.role.in_(effective_roles(user))
    return select(grouped, first.c.role, first.c.type_code, first.c.created_at, first.c.first_id,
        case((visible, Task.title),else_=None).label('current_task_title'), first.c.frozen_title,
        case((comparable, True), else_=False).label('comparable'), expected.label('baseline_minutes'),
        case((complete, True), else_=False).label('complete'),
        case((missing, True), else_=False).label('missing_baseline')).join(first,
            first.c.task_id == grouped.c.task_id).join(all_counts, all_counts.c.task_id == grouped.c.task_id).outerjoin(Task,
                and_(Task.id == grouped.c.task_id, Task.tenant_id == user['tenant_id']))


def totals(db, user, start=None, end=None):
    comparisons = comparison_query(db, user, start, end).cte('effort_comparisons')
    row = db.execute(select(func.count().label('measured_tasks'), func.coalesce(func.sum(comparisons.c.operations),0).label('operations'),
        money_sum(db, comparisons.c.actual_minutes).label('actual'),
        func.coalesce(func.sum(case((comparisons.c.comparable,1),else_=0)),0).label('comparable_tasks'),
        money_sum(db, case((comparisons.c.comparable, comparisons.c.actual_minutes),else_=0)).label('comparable_actual'),
        money_sum(db, case((comparisons.c.comparable, comparisons.c.baseline_minutes),else_=0)).label('baseline'),
        func.coalesce(func.sum(comparisons.c.limited_sources),0).label('limited_sources'))).mappings().one()
    actual, baseline, comparable_actual = (Decimal(str(row[key])) for key in ('actual','baseline','comparable_actual'))
    return {'measured_tasks':row['measured_tasks'], 'operations':row['operations'], 'actual_minutes':format(actual,'.2f'),
        'comparable_tasks':row['comparable_tasks'], 'comparable_actual_minutes':format(comparable_actual,'.2f'),
        'comparable_baseline_minutes':format(baseline,'.2f'),
        'difference_minutes':format(baseline-comparable_actual,'.2f') if row['comparable_tasks'] else None,
        'limited_baseline_snapshots':row['limited_sources'], 'basis':BASIS, 'saved_labour_hours':None,
        'scope':'tenant' if manager(user) else 'own_measurements',
        'source_basis':'selected_active_operations_complete_task_historical_baseline_not_causal_savings'}


def groups_query(db,user,start=None,end=None):
    comparisons=comparison_query(db,user,start,end).cte('effort_group_comparisons')
    compared=select(comparisons.c.role,comparisons.c.type_code,func.count().label('comparable_tasks'),
        money_sum(db,comparisons.c.baseline_minutes).label('baseline'),
        money_sum(db,comparisons.c.actual_minutes).label('comparable_actual')).where(comparisons.c.comparable).group_by(
            comparisons.c.role,comparisons.c.type_code).cte('effort_compared_groups')
    measured=select(Entry.role,Entry.type_code,func.count(func.distinct(Entry.task_id)).label('measured_tasks'),
        func.count().label('operations'),money_sum(db,Entry.minutes).label('actual')).where(
            *entry_predicates(user,start,end)).group_by(Entry.role,Entry.type_code).cte('effort_measured_groups')
    return select(measured,func.coalesce(compared.c.comparable_tasks,0).label('comparable_tasks'),
        compared.c.baseline,compared.c.comparable_actual,(measured.c.role+literal(':')+measured.c.type_code).label('key')).outerjoin(
            compared,and_(compared.c.role==measured.c.role,compared.c.type_code==measured.c.type_code))
