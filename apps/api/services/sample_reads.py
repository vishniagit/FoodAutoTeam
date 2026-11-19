"""Bounded sample metadata and structurally validated evidence projections."""
from ..security import effective_roles
import json
from datetime import datetime
from sqlalchemy import String, LargeBinary, and_, case, cast, func, select
from ..models import SKU, Task
from ..sample_models import SupplierSample as Sample
from ..workspace_models import Supplier
from .employee_references import referenced_employees
from .task_access import can_work

META = ('id', 'supplier_id', 'sku_id', 'assignee_id', 'quantity', 'due_on', 'status', 'version', 'created_at', 'updated_at')
ACTIONS = {'requested', 'shipped', 'received', 'evaluated', 'accepted', 'rejected', 'reassigned', 'funded', 'sourced'}
HISTORY_BYTES = 524288
HISTORY_ENTRIES = 5000


def json_bytes(db, column):
    text = cast(column, String)
    return func.octet_length(text) if db.get_bind().dialect.name == 'postgresql' else func.length(cast(text, LargeBinary))


def array_size(db, column):
    kind = func.json_typeof(column) if db.get_bind().dialect.name == 'postgresql' else func.json_type(column)
    length = func.json_array_length(column)
    return case((kind == 'array', length), else_=None)


def query(tenant):
    return select(*(getattr(Sample, key) for key in META), func.substr(Sample.tracking, 1, 201).label('tracking'),
        Sample.request_key.startswith('pp3:').label('research'),
        SKU.code.label('sku_code'), SKU.name.label('sku_name'), Supplier.name.label('supplier_name'),
        SKU.id.label('linked_sku'), Supplier.id.label('linked_supplier')).outerjoin(SKU,
        and_(SKU.id == Sample.sku_id, SKU.tenant_id == tenant)).outerjoin(Supplier,
        and_(Supplier.id == Sample.supplier_id, Supplier.tenant_id == tenant)).where(Sample.tenant_id == tenant)


def present(db, user, rows):
    people = referenced_employees(db, user['tenant_id'], (row['assignee_id'] for row in rows))
    result = []
    for row in rows:
        employee = people.get(row['assignee_id'])
        if employee and (not isinstance(employee.roles, list) or not all(isinstance(role, str) for role in employee.roles)):
            employee = None
        item = {key: value for key, value in row.items() if key not in {'linked_sku', 'linked_supplier', 'research'}}
        linked = bool(row['linked_sku'] and row['linked_supplier'])
        item.update(parent_links_complete=linked, assignee_name=employee.name if employee else None,
            can_work=linked and not row['research'] and can_work(db, Task(role='buyer', assignee_id=row['assignee_id']), user, employee=employee),
            can_decide=linked and not row['research'] and bool(effective_roles(user) & {'product_manager', 'head', 'admin'}))
        item['tracking_state'] = 'available' if len(item['tracking']) <= 200 else 'source_limit_exceeded'
        if item['tracking_state'] != 'available': item['tracking'] = None
        result.append(item)
    return result


def history_header(db, identity, tenant):
    return db.execute(select(Sample.version, array_size(db, Sample.history).label('count'),
        json_bytes(db, Sample.history).label('bytes')).where(Sample.id == identity, Sample.tenant_id == tenant)).mappings().first()


def history_state(header):
    if header['count'] is None: return 'invalid_source'
    if header['count'] > HISTORY_ENTRIES or header['bytes'] > HISTORY_BYTES: return 'source_limit_exceeded'
    return 'available'


def detail(db, identity, tenant):
    fields = []
    for key, bound in (('criteria', 32768), ('evaluation', 262144)):
        column = getattr(Sample, key)
        fields.extend([case((json_bytes(db, column) <= bound, column), else_=None).label(key),
            (json_bytes(db, column) > bound).label(key+'_limited')])
    fields.extend([func.substr(Sample.note, 1, 4001).label('note'),
        func.substr(Sample.decision_reason, 1, 2001).label('decision_reason'),
        func.substr(Sample.decided_by, 1, 1025).label('decided_by')])
    return db.execute(query(tenant).add_columns(*fields).where(Sample.id == identity)).mappings().first()


def valid_criteria(value):
    return isinstance(value, list) and 1 <= len(value) <= 20 and all(isinstance(s, str) and 3 <= len(s) <= 200 for s in value) and len({s.casefold() for s in value}) == len(value)


def valid_evaluation(value, criteria):
    if value == {}: return True
    if not isinstance(value, dict) or not valid_criteria(criteria): return False
    scores = value.get('scores')
    return (isinstance(scores, list) and len(scores) == len(criteria)
        and all(isinstance(item, dict) and item.get('criterion') == criterion and type(item.get('score')) is int
            and 1 <= item['score'] <= 5 and isinstance(item.get('comment'), str) and 3 <= len(item['comment']) <= 2000
            for item, criterion in zip(scores, criteria))
        and isinstance(value.get('reason'), str) and 3 <= len(value['reason']) <= 2000)


def evidence(item):
    criteria_limited = item.pop('criteria_limited')
    evaluation_limited = item.pop('evaluation_limited')
    limited = criteria_limited or evaluation_limited or (item['decided_by'] is not None and len(item['decided_by']) > 1024)
    if item['decided_by'] is not None and len(item['decided_by']) > 1024: item['decided_by'] = None
    valid = valid_criteria(item['criteria']) and valid_evaluation(item['evaluation'], item['criteria'])
    valid = valid and len(item['note']) <= 4000 and len(item['decision_reason']) <= 2000
    item['source_state'] = 'source_limit_exceeded' if limited else 'available' if valid else 'invalid_source'
    if item['source_state'] != 'available':
        for key in ('criteria', 'evaluation', 'note', 'decision_reason'): item[key] = None
    elif item['evaluation']:
        item['evaluation'] = {'reason':item['evaluation']['reason'], 'scores':[
            {key: score[key] for key in ('criterion', 'score', 'comment')} for score in item['evaluation']['scores']]}
    return item


def history_query(db, tenant, identity):
    if db.get_bind().dialect.name == 'postgresql':
        entries = func.json_array_elements(Sample.history).table_valued('value', with_ordinality='ordinality').render_derived()
        ordinal = entries.c.ordinality - 1
    else:
        entries = func.json_each(Sample.history).table_valued('key', 'value')
        from sqlalchemy import Integer
        ordinal = cast(entries.c.key, Integer)
    return select(ordinal.label('ordinal'), entries.c.value).select_from(Sample).join(entries, and_(True)).where(
        Sample.tenant_id == tenant, Sample.id == identity), ordinal


def history_entry(row):
    value = row['value']
    if isinstance(value, str):
        try: value = json.loads(value)
        except (ValueError, TypeError): return None
    if not isinstance(value, dict): return None
    if not isinstance(value.get('action'), str) or value['action'] not in ACTIONS or type(value.get('version')) is not int or value['version'] < 1: return None
    if not isinstance(value.get('actor'), str) or len(value['actor']) > 1024: return None
    if not isinstance(value.get('at'), str) or len(value['at']) > 64: return None
    try: datetime.fromisoformat(value['at'])
    except ValueError: return None
    return {key: value[key] for key in ('action', 'actor', 'at', 'version')}
