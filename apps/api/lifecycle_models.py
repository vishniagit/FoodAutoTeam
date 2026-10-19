"""Cross-domain internal automation and evidence for B2B product launches."""
from datetime import date, datetime
from sqlalchemy import Boolean, Date, DateTime, Integer, JSON, String, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class LifecyclePolicy(Entity, Base):
    __tablename__ = 'lifecycle_policies'
    __table_args__ = (UniqueConstraint('tenant_id'),)
    rules: Mapped[dict] = mapped_column(JSON, default=dict)
    creator: Mapped[str] = mapped_column(String(200))
    actor_roles: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    cursors: Mapped[dict] = mapped_column(JSON, default=dict)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_result: Mapped[dict] = mapped_column(JSON, default=dict)


class LifecycleCase(Entity, Base):
    __tablename__ = 'lifecycle_cases'
    __table_args__ = (UniqueConstraint('tenant_id', 'rule', 'object_id'),)
    rule: Mapped[str] = mapped_column(String(30))
    object_id: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    task_id: Mapped[str | None] = mapped_column(String, nullable=True)
    # A human closing a task suppresses repeats until this condition resolves.
    occurrence: Mapped[int] = mapped_column(Integer, default=1)


class B2BTrack(Entity, Base):
    __tablename__ = 'b2b_product_tracks'
    __table_args__ = (UniqueConstraint('tenant_id', 'deal_id', 'sku_id'), Index('ix_b2b_due', 'tenant_id', 'due_on', 'id'))
    deal_id: Mapped[str] = mapped_column(String)
    sku_id: Mapped[str] = mapped_column(String)
    dossier_id: Mapped[str | None] = mapped_column(String, nullable=True)
    stage: Mapped[str] = mapped_column(String(30), default='sample')
    due_on: Mapped[date] = mapped_column(Date)
    next_step: Mapped[str] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(Integer, default=1)


class B2BEvidence(Entity, Base):
    __tablename__ = 'b2b_product_evidence'
    __table_args__ = (UniqueConstraint('tenant_id', 'request_key'), Index('ix_b2b_evidence_page', 'tenant_id', 'track_id', 'created_at', 'id'))
    track_id: Mapped[str] = mapped_column(String)
    request_key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(30))
    source_ref: Mapped[str] = mapped_column(String(500))
    note: Mapped[str] = mapped_column(String(2000))
    actor: Mapped[str] = mapped_column(String(200))
    snapshot: Mapped[dict] = mapped_column(JSON)
