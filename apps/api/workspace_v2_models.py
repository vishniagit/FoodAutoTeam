"""Versioned signal rules for the new role workspace."""
from datetime import date, datetime
from sqlalchemy import String, Integer, JSON, Date, DateTime, UniqueConstraint, Boolean
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity

class WorkspaceSignalRule(Entity, Base):
    __tablename__ = 'workspace_signal_rules'
    __table_args__ = (UniqueConstraint('tenant_id','code',name='uq_workspace_signal_rule'),)
    code: Mapped[str] = mapped_column(String(20))
    mode: Mapped[str] = mapped_column(String(20),default='observe')
    config: Mapped[dict] = mapped_column(JSON,default=dict)
    version: Mapped[int] = mapped_column(Integer,default=1)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_result: Mapped[dict | None] = mapped_column(JSON)
    observations: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}')
    assignee_id: Mapped[str | None] = mapped_column(String, nullable=True)


class WorkspaceTaskTemplate(Entity, Base):
    """Tenant overrides of the typed task catalogue; task checklists stay frozen."""
    __tablename__ = 'workspace_task_templates'
    __table_args__ = (UniqueConstraint('tenant_id', 'code', name='uq_workspace_task_template'),)
    code: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(200))
    checklist: Mapped[list] = mapped_column(JSON)
    business_minutes: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)

class WorkspaceOrderBatch(Entity, Base):
    __tablename__ = 'workspace_order_batches'
    __table_args__ = (UniqueConstraint('tenant_id','idempotency_key',name='uq_workspace_order_batch'),)
    idempotency_key: Mapped[str] = mapped_column(String(36))
    request_hash: Mapped[str] = mapped_column(String(64))
    author: Mapped[str] = mapped_column(String(200))
    result: Mapped[dict] = mapped_column(JSON)

class WorkspaceProductDetail(Entity, Base):
    __tablename__ = 'workspace_product_details'
    __table_args__ = (UniqueConstraint('tenant_id','sku_id',name='uq_workspace_product_detail'),)
    sku_id: Mapped[str] = mapped_column(String())
    is_bundle: Mapped[bool] = mapped_column(Boolean,default=False)
    photo_url: Mapped[str | None] = mapped_column(String(2000))

class WorkspaceReplyTemplate(Entity, Base):
    """Answer templates for buyer reviews, editable by the team."""
    __tablename__ = 'workspace_reply_templates'
    __table_args__ = (UniqueConstraint('tenant_id','code',name='uq_workspace_reply_template'),)
    code: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(String(4000))
    active: Mapped[bool] = mapped_column(Boolean,default=True)
    version: Mapped[int] = mapped_column(Integer,default=1)


class WorkspaceTaskSchedule(Entity, Base):
    """A task that repeats every day, week or month; the worker sets each one."""
    __tablename__ = 'workspace_task_schedules'
    title: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(40))
    priority: Mapped[str] = mapped_column(String(10),default='normal')
    every: Mapped[str] = mapped_column(String(10))
    weekday: Mapped[int | None] = mapped_column(Integer)
    monthday: Mapped[int | None] = mapped_column(Integer)
    move_to_workday: Mapped[bool] = mapped_column(Boolean, default=False, server_default='false')
    due_days: Mapped[int] = mapped_column(Integer,default=0)
    sku_id: Mapped[str | None] = mapped_column(String)
    active: Mapped[bool] = mapped_column(Boolean,default=True)
    next_on: Mapped[date] = mapped_column(Date)
    author: Mapped[str] = mapped_column(String(200))
    last_task_id: Mapped[str | None] = mapped_column(String)
    checklist: Mapped[list] = mapped_column(JSON,default=list,server_default='[]')
    version: Mapped[int] = mapped_column(Integer,default=1)
    weekdays: Mapped[list] = mapped_column(JSON, default=list, server_default='[]')
    interval_days: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    anchor_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    assignee_id: Mapped[str | None] = mapped_column(String, nullable=True)


class WorkspaceProcess(Entity, Base):
    """How the team does a recurring piece of work: steps, each with a responsible role and days."""
    __tablename__ = 'workspace_processes'
    title: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str] = mapped_column(String(2000),default='')
    trigger: Mapped[str] = mapped_column(String(500),default='')
    owner_role: Mapped[str] = mapped_column(String(40))
    steps: Mapped[list] = mapped_column(JSON,default=list)
    active: Mapped[bool] = mapped_column(Boolean,default=True)
    author: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer,default=1)


class WorkspaceProcessRun(Entity, Base):
    """One launch of a process: the steps as they were, each with the task it set."""
    __tablename__ = 'workspace_process_runs'
    process_id: Mapped[str] = mapped_column(String,index=True)
    title: Mapped[str] = mapped_column(String(200))
    started_on: Mapped[date] = mapped_column(Date)
    started_by: Mapped[str] = mapped_column(String(200))
    steps: Mapped[list] = mapped_column(JSON,default=list)
    cancelled: Mapped[bool] = mapped_column(Boolean,default=False)
    version: Mapped[int] = mapped_column(Integer,default=1)
