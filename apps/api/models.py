from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4
from sqlalchemy import column, JSON, Boolean, CheckConstraint, Date, DateTime, Integer, Numeric, String, UniqueConstraint, Index, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

def now():
    return datetime.now(timezone.utc)

class Base(DeclarativeBase):
    pass

class Entity:
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

class Task(Entity, Base):
    __tablename__ = 'tasks'
    __table_args__ = (Index('ix_tasks_parent', 'tenant_id', 'parent_id'), Index('uq_tasks_schedule_day', 'tenant_id', 'schedule_id', 'schedule_on', unique=True), Index('ix_tasks_tenant_created_id', 'tenant_id', 'created_at', 'id'), Index('uq_active_generated_task', 'tenant_id', 'source', 'object_ref', unique=True, sqlite_where=text("source != 'manual' AND status NOT IN ('done', 'cancelled')"), postgresql_where=text("source != 'manual' AND status NOT IN ('done', 'cancelled')")),)
    title: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String)
    assignee_id: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default='open')
    priority: Mapped[str] = mapped_column(String, default='normal')
    source: Mapped[str] = mapped_column(String, default='manual')
    object_ref: Mapped[str | None] = mapped_column(String, nullable=True)
    type_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    sla_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}')
    checklist: Mapped[list] = mapped_column(JSON, default=list, server_default='[]')
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)

    approval_state: Mapped[str] = mapped_column(String(20), default='none', server_default='none')
    # Stage within a company task type (release 10); None for built-in types.
    stage: Mapped[str | None] = mapped_column(String(60), nullable=True)
    parent_id: Mapped[str | None] = mapped_column(String, nullable=True)
    schedule_id: Mapped[str | None] = mapped_column(String, nullable=True)
    schedule_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class TaskDependency(Entity, Base):
    __tablename__ = 'task_dependencies'
    __table_args__ = (UniqueConstraint('tenant_id', 'task_id', 'blocked_by_id'),)
    task_id: Mapped[str] = mapped_column(String)
    blocked_by_id: Mapped[str] = mapped_column(String)


class TaskMention(Entity, Base):
    __tablename__ = 'task_mentions'
    __table_args__ = (UniqueConstraint('tenant_id', 'comment_id', 'employee_id'),)
    task_id: Mapped[str] = mapped_column(String)
    comment_id: Mapped[str] = mapped_column(String)
    employee_id: Mapped[str] = mapped_column(String)


class TaskTelegramDelivery(Entity, Base):
    __tablename__ = 'task_telegram_deliveries'
    __table_args__ = (UniqueConstraint('tenant_id', 'subject', 'kind', 'window_key'),)
    subject: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30))
    window_key: Mapped[str] = mapped_column(String(200))
    state: Mapped[str] = mapped_column(String(20), default='pending')
    task_id: Mapped[str | None] = mapped_column(String, nullable=True)
    text: Mapped[str] = mapped_column(String(4000))


class TaskApprovalTemplate(Entity, Base):
    __tablename__ = 'task_approval_templates'
    name: Mapped[str] = mapped_column(String(150))
    steps: Mapped[list] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default='true')
    version: Mapped[int] = mapped_column(Integer, default=1, server_default='1')


class TaskApproval(Entity, Base):
    __tablename__ = 'task_approvals'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'task_id', 'round_no', 'step_order', name='uq_task_approval_round_step'),
        CheckConstraint('step_order BETWEEN 1 AND 6', name='ck_task_approval_order'),
        CheckConstraint("(approver_user_id IS NULL) <> (approver_role IS NULL)", name='ck_task_approval_target'),
        CheckConstraint("status IN ('waiting','pending','approved','rejected','skipped')", name='ck_task_approval_status'),
        Index('ix_task_approvals_pending', 'tenant_id', 'status', 'task_id'),
    )
    task_id: Mapped[str] = mapped_column(String)
    round_no: Mapped[int] = mapped_column(Integer)
    step_order: Mapped[int] = mapped_column(Integer)
    approver_user_id: Mapped[str | None] = mapped_column(String, nullable=True)
    approver_role: Mapped[str | None] = mapped_column(String, nullable=True)
    label: Mapped[str] = mapped_column(String(150))
    status: Mapped[str] = mapped_column(String(20))
    requested_by: Mapped[str] = mapped_column(String)
    requested_role: Mapped[str] = mapped_column(String)
    decided_by: Mapped[str | None] = mapped_column(String, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    comment: Mapped[str | None] = mapped_column(String(4000), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default='1')

class SKU(Entity, Base):
    __tablename__ = 'skus'
    is_component: Mapped[bool] = mapped_column(Boolean, default=False, server_default='false')
    code: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)
    category: Mapped[str] = mapped_column(String)
    stock: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    cost: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    channels: Mapped[list] = mapped_column(JSON, default=list)
    brand: Mapped[str] = mapped_column(String(120), default='', server_default='')
    ean: Mapped[str | None] = mapped_column(String(13), nullable=True)
    status: Mapped[str] = mapped_column(String, default='draft', server_default='draft')
    # Why a product is switched off (paused / archived) and when a pause should end.
    status_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)
    status_reason_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    policy_defaults: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    resume_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    __table_args__ = (UniqueConstraint('tenant_id', 'code'), Index('uq_tenant_ean', 'tenant_id', 'ean', unique=True), Index('ix_skus_tenant_created_id', 'tenant_id', 'created_at', 'id'))

class SkuStatusEvent(Entity, Base):
    """Append-only history of product status changes with the reason given."""
    __tablename__ = 'sku_status_events'
    __table_args__ = (Index('ix_sku_status_events_sku', 'tenant_id', 'sku_id', 'created_at'),)
    sku_id: Mapped[str] = mapped_column(String)
    from_status: Mapped[str] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(30), nullable=True)
    reason_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    resume_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    actor: Mapped[str] = mapped_column(String(200))
    actor_name: Mapped[str] = mapped_column(String(200), default='')

class Rule(Entity, Base):
    __tablename__ = 'rules'
    __table_args__ = (UniqueConstraint('tenant_id', 'kind'),)
    kind: Mapped[str] = mapped_column(String)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    threshold: Mapped[int] = mapped_column(Integer, default=100)
    schedule_minutes: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    config_version: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)

class ApprovalTemplate(Entity, Base):
    __tablename__ = 'approval_templates'
    __table_args__ = (UniqueConstraint('tenant_id','name'),)
    name: Mapped[str] = mapped_column(String(150))
    roles: Mapped[list] = mapped_column(JSON)
    mode: Mapped[str] = mapped_column(String, default='sequential', server_default='sequential')
    version: Mapped[int] = mapped_column(Integer, default=1)

class Approval(Entity, Base):
    __tablename__ = 'approvals'
    __table_args__ = (Index('uq_pending_object_approval', 'tenant_id', 'object_type', 'object_id', unique=True, sqlite_where=text("object_id IS NOT NULL AND status = 'pending'"), postgresql_where=text("object_id IS NOT NULL AND status = 'pending'")),)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(4000), default='')
    requester: Mapped[str] = mapped_column(String)
    requester_roles: Mapped[list] = mapped_column(JSON)
    template_id: Mapped[str] = mapped_column(String)
    route: Mapped[list] = mapped_column(JSON)
    mode: Mapped[str] = mapped_column(String, default='sequential', server_default='sequential')
    current_step: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String, default='pending')
    version: Mapped[int] = mapped_column(Integer, default=1)
    object_type: Mapped[str] = mapped_column(String, default='proposal')
    object_id: Mapped[str | None] = mapped_column(String, nullable=True)
    object_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)

class ApprovalDecision(Entity, Base):
    __tablename__ = 'approval_decisions'
    __table_args__ = (UniqueConstraint('tenant_id', 'approval_id', 'step'),)
    approval_id: Mapped[str] = mapped_column(String, index=True)
    step: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String)
    actor: Mapped[str] = mapped_column(String)
    decision: Mapped[str] = mapped_column(String)
    comment: Mapped[str] = mapped_column(String(2000), default='')

class Notification(Entity, Base):
    __tablename__ = 'notifications'
    __table_args__ = (UniqueConstraint('tenant_id', 'kind', 'object_ref', 'role'), Index('ix_notifications_tenant_created_id', 'tenant_id', 'created_at', 'id'),
        Index('ix_notifications_tenant_event_id','tenant_id','last_event_at','id'))
    kind: Mapped[str] = mapped_column(String)
    object_ref: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String)
    subject: Mapped[str | None] = mapped_column(String(200), nullable=True)
    title: Mapped[str] = mapped_column(String(250))
    event_count: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    # Business-event time never changes when a role or an individual reads it.
    last_event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda context: context.get_current_parameters().get('created_at') or now(),server_default=text('CURRENT_TIMESTAMP'))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    read_by: Mapped[str | None] = mapped_column(String, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NotificationRead(Entity, Base):
    __tablename__='notification_reads'
    __table_args__=(UniqueConstraint('tenant_id','subject','notification_id',name='uq_notification_read_subject'),
        CheckConstraint('seen_event_count >= 1',name='ck_notification_read_count'))
    subject: Mapped[str] = mapped_column(String(200))
    notification_id: Mapped[str] = mapped_column(String)
    seen_event_count: Mapped[int] = mapped_column(Integer)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

class Audit(Entity, Base):
    __tablename__ = 'audit'
    __table_args__ = (Index('ix_audit_tenant_created_id', 'tenant_id', 'created_at', 'id'),
        Index('ix_audit_business_version', 'tenant_id', column('created_at').desc(), column('id').desc(),
              postgresql_where=text("action NOT LIKE 'platform.snapshot%' AND action NOT LIKE 'auth.%' AND action NOT LIKE 'platform.prefs.%'"),
              sqlite_where=text("action NOT LIKE 'platform.snapshot%' AND action NOT LIKE 'auth.%' AND action NOT LIKE 'platform.prefs.%'")),)
    actor: Mapped[str] = mapped_column(String)
    action: Mapped[str] = mapped_column(String)
    detail: Mapped[dict] = mapped_column(JSON)

class DemoSession(Base):
    __tablename__ = 'demo_sessions'
    __table_args__ = (Index('ix_demo_session_role_expiry', 'role', 'expires_at'), UniqueConstraint('public_id', name='uq_demo_sessions_public_id'))
    token_hash: Mapped[str] = mapped_column(String, primary_key=True)
    public_id: Mapped[str] = mapped_column(String(36), default=lambda: str(uuid4()))
    role: Mapped[str] = mapped_column(String)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

class OIDCSession(Base):
    __tablename__ = 'oidc_sessions'
    __table_args__ = (Index('ix_oidc_session_subject_expiry', 'tenant_id', 'subject', 'expires_at'), UniqueConstraint('public_id', name='uq_oidc_sessions_public_id'))
    token_hash: Mapped[str] = mapped_column(String, primary_key=True)
    public_id: Mapped[str] = mapped_column(String(36), default=lambda: str(uuid4()))
    subject: Mapped[str] = mapped_column(String)
    tenant_id: Mapped[str] = mapped_column(String)
    roles: Mapped[list] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

class LoginState(Base):
    __tablename__ = 'login_states'
    state_hash: Mapped[str] = mapped_column(String, primary_key=True)
    verifier: Mapped[str] = mapped_column(String)
    nonce: Mapped[str] = mapped_column(String)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
