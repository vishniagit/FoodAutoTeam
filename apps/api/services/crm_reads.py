"""Selective bounded CRM projections. Read ACL/money access follows legacy CRM."""
from decimal import Decimal, localcontext
from sqlalchemy import and_, select, func
from ..models import Task
from ..workspace_models import Customer, Deal, CRMActivity
from .employee_references import referenced_employees
from .operations import money
from .task_access import can_work
from .task_visibility import task_predicates

STAGES = ('new', 'qualified', 'proposal', 'negotiation', 'won', 'lost')
CUSTOMER_META = ('id', 'name', 'company', 'active', 'version', 'created_at', 'updated_at')
CUSTOMER_DETAIL = (*CUSTOMER_META, 'email', 'phone', 'source', 'note')
DEAL_META = ('id', 'customer_id', 'title', 'amount', 'stage', 'owner_role', 'assignee_id', 'expected_on', 'version', 'created_at', 'updated_at')


def customers_query(tenant, exact=False):
    fields = CUSTOMER_DETAIL if exact else CUSTOMER_META
    return select(*(getattr(Customer, field) for field in fields)).where(Customer.tenant_id == tenant)


def deals_query(tenant, exact=False):
    fields = (*DEAL_META, 'loss_reason') if exact else DEAL_META
    return select(*(getattr(Deal, field) for field in fields), Customer.name.label('customer_name'),
        Customer.active.label('customer_active'), Customer.id.label('linked_customer_id')).outerjoin(Customer,
        and_(Customer.id == Deal.customer_id, Customer.tenant_id == tenant)).where(Deal.tenant_id == tenant)


def present_deals(db, user, rows):
    people = referenced_employees(db, user['tenant_id'], (row['assignee_id'] for row in rows))
    result = []
    for row in rows:
        employee = people.get(row['assignee_id'])
        # Invalid stored role containers never act as an assignment authority.
        if employee and (not isinstance(employee.roles, list) or not all(isinstance(role, str) for role in employee.roles)):
            employee = None
        item = {key: value for key, value in row.items() if key != 'linked_customer_id'}
        item.update(amount=str(money(row['amount'])), assignee_name=employee.name if employee else None,
            parent_links_complete=row['linked_customer_id'] is not None,
            can_update=can_work(db, Task(role=row['owner_role'], assignee_id=row['assignee_id']), user, employee=employee))
        result.append(item)
    return result


def activities_query(user, deal_id, exact=False):
    content = [CRMActivity.text, CRMActivity.actor] if exact else [func.substr(CRMActivity.text, 1, 200).label('text_excerpt'),
        (func.length(CRMActivity.text) > 200).label('text_truncated')]
    return select(CRMActivity.id, CRMActivity.kind, CRMActivity.created_at, *content,
        CRMActivity.task_id.is_not(None).label('has_task_reference'), Task.id.label('task_id'),
        Task.title.label('task_title'), Task.status.label('task_status')).outerjoin(Task,
        and_(Task.id == CRMActivity.task_id, *task_predicates(user))).where(
            CRMActivity.tenant_id == user['tenant_id'], CRMActivity.deal_id == deal_id)


def present_activity(row):
    value = dict(row)
    value['task_visibility'] = 'visible' if row['task_id'] else 'not_visible_or_unavailable' if row['has_task_reference'] else 'none'
    return value


class _MoneySum:
    def __init__(self):
        self.total = Decimal(0)

    def step(self, value):
        if value is None: return
        # Match SQLAlchemy Numeric(..., 2) conversion of each persisted SQLite
        # float before summing, instead of adding binary floats in SQLite SUM.
        amount = Decimal(format(value, '.2f')) if isinstance(value, float) else Decimal(value)
        with localcontext() as context:
            context.prec = 40
            self.total += amount

    def finalize(self):
        return format(self.total, 'f')


def money_sum(db, expression):
    if db.get_bind().dialect.name != 'sqlite': return func.coalesce(func.sum(expression), 0)
    connection = db.connection().connection.driver_connection
    connection.create_aggregate('slim_crm_money_sum', 1, _MoneySum)
    return func.coalesce(func.slim_crm_money_sum(expression), '0')
