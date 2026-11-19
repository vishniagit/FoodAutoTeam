"""Authorization, policy and transaction helpers shared by AK1 and AK2."""
import os
from datetime import datetime, timedelta
from hashlib import sha256
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import BigInteger, bindparam, func, select

from ..committee_models import CommitteeCommand, CommitteePolicy
from ..committee_schemas import Policy
from ..domains.business_calendar import calendar_for
from ..models import now
from ..security import permissions
from ..workspace_models import Employee
from .audit import log
from .calculation_center import whole_workspace
from .catalog_code_reservation import writer_lease
from .sku_launch import digest


def denied(message='Недостаточно прав для работы с комитетом'):
    raise HTTPException(403, message)


def invalid(message):
    raise HTTPException(422, message)


def stale(message='Данные изменились. Обновите страницу'):
    raise HTTPException(409, message)


def need(user, permission):
    whole_workspace(user)
    if permission not in permissions(user):
        denied()


def can_configure(user):
    return bool(permissions(user) & {'committee.manage', 'settings.write'})


def pilot_enabled(tenant):
    configured = os.getenv('ASSORTMENT_COMMITTEE_TENANTS', '')
    return tenant in {value.strip() for value in configured.split(',') if value.strip()}


def rows(model, tenant):
    return select(model).where(model.tenant_id == tenant)


def get(db, model, tenant, identity, lock=False):
    query = rows(model, tenant).where(model.id == identity)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    record = db.scalar(query)
    if record is None:
        raise HTTPException(404, 'Объект комитета не найден')
    return record


def lock_tenant(db, tenant):
    if db.get_bind().dialect.name == 'postgresql':
        key = int.from_bytes(sha256(('assortment-committee:' + tenant).encode()).digest()[:8], 'big', signed=True)
        db.execute(select(func.pg_advisory_xact_lock(bindparam('committee_lock', key, type_=BigInteger))))
    else:
        writer_lease(db)


def command(db, user, action, identity, body, apply):
    """Serialize committee writes per organization; the action and receipt commit together."""
    tenant = user['tenant_id']
    lock_tenant(db, tenant)
    fingerprint = digest([user['id'], action, identity, body.model_dump(mode='json')])
    previous = db.scalar(rows(CommitteeCommand, tenant).where(CommitteeCommand.request_key == body.request_key))
    if previous is not None:
        if previous.fingerprint != fingerprint:
            stale('Ключ запроса уже применён к другому действию')
        return previous.target_id
    target = apply()
    db.add(CommitteeCommand(tenant_id=tenant, request_key=body.request_key, fingerprint=fingerprint, target_id=target))
    db.commit()
    return target


def version(record, body):
    if (record.version if record is not None else 0) != body.expected_version:
        stale()


def staff(db, tenant):
    return {
        employee.id: employee for employee in db.scalars(rows(Employee, tenant)
            .where(Employee.active.is_(True), Employee.subject.is_not(None))
            .order_by(Employee.name, Employee.id))
    }


def staff_view(employees):
    return [{'id': employee.id, 'name': employee.name, 'roles': employee.roles} for employee in employees.values()]


def policy_at(db, tenant):
    return db.scalar(rows(CommitteePolicy, tenant).order_by(CommitteePolicy.version.desc()).limit(1))


def timezone(db, tenant):
    return calendar_for(db, tenant)['timezone']


def settings(db, user):
    whole_workspace(user)
    if not can_configure(user):
        denied()
    tenant = user['tenant_id']
    saved = policy_at(db, tenant)
    return {'version': saved.version if saved else 0, 'recommended': saved is None, 'timezone': timezone(db, tenant),
            'policy': saved.settings if saved else Policy(), 'employees': staff_view(staff(db, tenant))}


def seat_assignments(policy, employees, replacements=()):
    seat_ids = {seat.employee_id for seat in policy.members if seat.deputy_id}
    if not set(replacements) <= seat_ids or len(replacements) != len(set(replacements)):
        invalid('Заменить можно только место с назначенным заместителем')
    assignments = []
    for seat in policy.members:
        substituted = seat.employee_id in replacements
        identity = seat.deputy_id if substituted else seat.employee_id
        employee = employees.get(identity)
        if employee is None:
            invalid('В составе есть сотрудник без действующей учётной записи')
        assignments.append((seat, employee, substituted))
    for required, role, label in ((policy.require_head, 'head', 'руководителя'),
                                  (policy.require_finance, 'finance', 'финансиста')):
        if required and not any(seat.voting and role in employee.roles for seat, employee, _ in assignments):
            invalid(f'Назначьте голосующее место для {label}')
    return assignments


def save_settings(db, user, body):
    whole_workspace(user)
    if not can_configure(user):
        denied()
    tenant = user['tenant_id']
    version(policy_at(db, tenant), body)
    policy = body.policy
    employees = staff(db, tenant)
    if not policy.members:
        invalid('Назначьте сотрудников комитета')
    seat_assignments(policy, employees)
    if any(m.deputy_id and m.deputy_id not in employees for m in policy.members):
        invalid('Заместитель должен быть действующим сотрудником вашей организации')
    if policy.secretary_id and policy.secretary_id not in {seat.employee_id for seat in policy.members}:
        invalid('Секретарь должен быть в составе')
    payload = policy.model_dump(mode='json')
    saved = CommitteePolicy(tenant_id=tenant, version=body.expected_version + 1, settings=payload, author=user['id'])
    db.add(saved)
    db.flush()
    log(db, user, 'committee.policy_saved', {'id': saved.id, 'version': saved.version, 'settings': payload})
    return saved.id


def weekly_slot(policy, zone, after=None):
    local = (after or now()).astimezone(ZoneInfo(zone))
    day = local.date() + timedelta(days=(policy.weekday - local.weekday()) % 7)
    slot = datetime.combine(day, policy.local_time, tzinfo=local.tzinfo)
    return (slot if slot > local else slot + timedelta(days=7)).astimezone(ZoneInfo('UTC'))
