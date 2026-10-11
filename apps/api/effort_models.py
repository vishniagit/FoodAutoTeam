from datetime import date
from decimal import Decimal
from sqlalchemy import Boolean, Date, Index, Integer, JSON, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class EffortBaseline(Entity, Base):
    __tablename__ = 'effort_baselines'
    __table_args__ = (UniqueConstraint('tenant_id','type_code','role','period_start','period_end'),)
    type_code: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(50))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    minutes_per_task: Mapped[Decimal] = mapped_column(Numeric(10,2))
    sample_tasks: Mapped[int] = mapped_column(Integer)
    source_note: Mapped[str] = mapped_column(String(2000))
    enabled: Mapped[bool] = mapped_column(Boolean,default=True)
    version: Mapped[int] = mapped_column(Integer,default=1)


class TaskEffort(Entity, Base):
    __tablename__ = 'task_efforts'
    __table_args__ = (UniqueConstraint('tenant_id','task_id','operation_key'),
        UniqueConstraint('tenant_id','idempotency_key'),
        Index('uq_task_effort_final','tenant_id','task_id',unique=True,
            sqlite_where=text("final_for_task = 1 AND status = 'active'"),
            postgresql_where=text("final_for_task = true AND status = 'active'")),)
    task_id: Mapped[str] = mapped_column(String)
    operation_key: Mapped[str] = mapped_column(String(100))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String(50))
    type_code: Mapped[str] = mapped_column(String(80))
    worked_on: Mapped[date] = mapped_column(Date)
    minutes: Mapped[Decimal] = mapped_column(Numeric(10,2))
    source_note: Mapped[str] = mapped_column(String(2000))
    final_for_task: Mapped[bool] = mapped_column(Boolean,default=False)
    task_snapshot: Mapped[dict] = mapped_column(JSON)
    baseline_snapshot: Mapped[dict | None] = mapped_column(JSON,nullable=True)
    status: Mapped[str] = mapped_column(String(20),default='active')
    void_reason: Mapped[str] = mapped_column(String(2000),default='')
    version: Mapped[int] = mapped_column(Integer,default=1)
