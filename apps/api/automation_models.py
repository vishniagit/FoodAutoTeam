"""Company task types and «если → то» automations (release 10)."""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity


class CompanyTaskType(Entity, Base):
    """A task type the company defines: defaults, checklist template and stages."""
    __tablename__ = 'company_task_types'
    __table_args__ = (UniqueConstraint('tenant_id', 'code', name='uq_company_task_type_code'),)
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(40))
    priority: Mapped[str] = mapped_column(String(10), default='normal')
    due_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checklist: Mapped[list] = mapped_column(JSON, default=list)
    stages: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[str] = mapped_column(String(200))


class Automation(Entity, Base):
    __tablename__ = 'automations'
    name: Mapped[str] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    trigger: Mapped[str] = mapped_column(String(60))
    conditions: Mapped[list] = mapped_column(JSON, default=list)
    actions: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[str] = mapped_column(String(200))
    run_count: Mapped[int] = mapped_column(Integer, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)


class AutomationRun(Entity, Base):
    """One automation on one event: done, skipped or failed. Unique per event."""
    __tablename__ = 'automation_runs'
    __table_args__ = (UniqueConstraint('tenant_id', 'automation_id', 'event_key', name='uq_automation_event'),
                      Index('ix_automation_runs_recent', 'tenant_id', 'automation_id', 'created_at'))
    automation_id: Mapped[str] = mapped_column(String)
    event_key: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class AutomationCursor(Entity, Base):
    """Where the worker stopped reading an event source for a tenant."""
    __tablename__ = 'automation_cursors'
    __table_args__ = (UniqueConstraint('tenant_id', 'source', name='uq_automation_cursor'),)
    source: Mapped[str] = mapped_column(String(20))
    position_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    position_id: Mapped[str] = mapped_column(String, default='')
