"""Synthetic v58–60 seed; caller supplies a disposable restore-test engine only.

No connection discovery, live database access or schema creation. One-shot IDs
reject reuse. Capture uses its real independent transactions and current period.
"""
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.models import Task, Notification, now
from apps.api.workspace_models import Employee
from apps.api.personal_delivery_models import PersonalDelivery
from apps.api.services import personal_delivery as personal
from apps.api.services import automatic_capture as capture
from apps.api.services import access_policy_runtime as access
from apps.api.services.access_policy import subject_hash
from apps.api.services.access_scope_guard import bind_effective_actor

TENANT = 'restore_fixture'
EMPLOYEE = 'restore-personal-employee'
SUBJECT = 'restore-verified-personal-subject'
TASK = 'restore-personal-task'
NOTICE = 'restore-personal-notification'


def seed(engine):
    """Return generated evidence IDs; never invent external delivery/identity proof."""
    admin = {'id': 'restore-synthetic-administrator', 'tenant_id': TENANT, 'roles': ['admin'], 'demo': False}
    actor = {'id': SUBJECT, 'tenant_id': TENANT, 'roles': ['buyer'], 'demo': False}
    # Fail before writes if the caller omitted the existing saved calendar.
    with Session(engine) as db:
        calendar = capture.calendar(db, TENANT)
        if db.scalar(select(Employee.id).where(Employee.id == EMPLOYEE)):
            raise ValueError('Disposable team-automation fixture already seeded')
        at = now()
        db.add(Employee(id=EMPLOYEE, tenant_id=TENANT, name='Synthetic verified-subject fixture', subject=SUBJECT,
                        roles=['buyer'], active=True, version=1))
        db.add(Task(id=TASK, tenant_id=TENANT, title='Synthetic registered stock task', role='buyer',
                    assignee_id=EMPLOYEE, source='stock_low', object_ref='restore-personal-stock', status='open',
                    due_at=at-timedelta(days=1), version=1))
        db.add(Notification(id=NOTICE, tenant_id=TENANT, kind='task.overdue', object_ref=TASK, role='buyer',
                            title='Synthetic internal personal reminder', created_at=at, updated_at=at))
        db.flush()
        event, _ = access.save(db, admin, subject_hash(SUBJECT), access.Input(
            version=0, identity_source={'kind': 'employee', 'employee_id': EMPLOYEE, 'version': 1},
            configuration={'brands': {'mode': 'all'}, 'categories': {'mode': 'all'}, 'denies': ['finance.read']},
            source_ref='Synthetic restore fixture', source_note='Manual synthetic linked subject declaration',
            idempotency_key=uuid4()))
        effective = bind_effective_actor(actor, access.resolve(db, actor))
        configured = personal.configure(db, effective, personal.Configure(
            version=0, enabled=True, kinds=['task.overdue'], timezone=calendar['timezone'],
            delay_minutes=0, idempotency_key=uuid4()))
        report = personal.tick(db, at=now())
        delivery = db.scalar(select(PersonalDelivery).where(PersonalDelivery.tenant_id == TENANT,
            PersonalDelivery.employee_id == EMPLOYEE, PersonalDelivery.notification_id == NOTICE))
        if delivery is None or report['created'] < 1:
            raise RuntimeError('Synthetic personal source did not produce internal evidence')
        acknowledgement = personal.acknowledge(db, effective, delivery.id,
            personal.ReadInput(version=delivery.version, idempotency_key=uuid4()))
        result = {'employee_id': EMPLOYEE, 'task_id': TASK, 'notification_id': NOTICE,
                  'access_evidence_id': event.id, 'personal_configuration_id': configured['id'],
                  'delivery_id': delivery.id, 'personal_read_event_id': acknowledgement['id']}
        db.commit()
    profile = capture.profile('buyer')
    policy = capture.save(engine, admin, capture.Settings(version=0, kind='role_dashboard', profile_role='buyer',
        enabled=True, accepted_permissions=profile['permissions'], accepted_profile_hash=profile['profile_hash'],
        calendar_version=calendar['version'], calendar_hash=calendar['calendar_hash'], run_minute=0,
        source_note='Synthetic manual current-period role-profile capture', idempotency_key=uuid4()))
    captured = capture.capture_one(engine, policy['id'], now())
    if not captured['captured']:
        raise RuntimeError('Synthetic capture requires unchanged calendar/profile and current due period')
    return {**result, 'capture_policy_id': policy['id'], 'capture_evidence_id': captured['id'],
            'tenant_id': TENANT, 'external_writes': 0, 'identity_provider_verified': False}
