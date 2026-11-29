"""Human-confirmed marketplace writes and cached category dictionaries."""
from datetime import date, datetime
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Index, Integer, JSON, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity

J = JSON().with_variant(JSONB(), 'postgresql')
STATUSES = ('draft', 'confirmed', 'running', 'done', 'failed', 'verify_failed', 'cancelled', 'dry_run_ok',
            'deferred', 'obsolete')


class MPAction(Entity, Base):
    __tablename__ = 'mp_actions'
    __table_args__ = (
        CheckConstraint("provider IN ('wb','ozon','ym')", name='ck_mp_actions_provider'),
        CheckConstraint('status IN (' + ','.join(repr(s) for s in STATUSES) + ')', name='ck_mp_actions_status'),
        Index('ix_mp_actions_queue', 'tenant_id', 'status', 'created_at', 'id'),
        Index('ix_mp_actions_subject', 'tenant_id', 'subject'),
        Index('ix_mp_actions_batch', 'tenant_id', 'batch_id'),
        Index('ix_mp_actions_deferred_due', 'deferred_until', 'id',
              postgresql_where=text("status = 'deferred'"), sqlite_where=text("status = 'deferred'")),
        # One running action per connected provider, across worker processes.
        Index('uq_mp_actions_running_provider', 'provider', unique=True,
              postgresql_where=text("status = 'running'"), sqlite_where=text("status = 'running'")),
    )
    provider: Mapped[str] = mapped_column(String(10))
    deferred_until: Mapped[date | None] = mapped_column(Date)
    deferred_by: Mapped[str | None] = mapped_column(String)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(String(40))
    subject: Mapped[str] = mapped_column(String(300))
    payload: Mapped[dict] = mapped_column(J)
    preview: Mapped[dict] = mapped_column(J)
    request: Mapped[dict] = mapped_column(J, default=dict)
    status: Mapped[str] = mapped_column(String(30), default='draft')
    response: Mapped[dict] = mapped_column(J, default=dict)
    error: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    batch_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str] = mapped_column(String(200))
    confirmed_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class MPActionLane(Base):
    """Durable shared pacing; also used by the disabled catalog scheduler."""
    __tablename__ = 'mp_action_lanes'
    provider: Mapped[str] = mapped_column(String(10), primary_key=True)
    next_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    catalog_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    catalog_cursor: Mapped[dict] = mapped_column(J, default=dict)


class MPCategory(Entity, Base):
    __tablename__ = 'mp_categories'
    __table_args__ = (UniqueConstraint('tenant_id', 'provider', 'external_id'),)
    provider: Mapped[str] = mapped_column(String(10))
    external_id: Mapped[str] = mapped_column(String(100))
    parent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    name: Mapped[str] = mapped_column(String(500))
    data: Mapped[dict] = mapped_column(J, default=dict)
    attributes_loaded: Mapped[bool] = mapped_column(Boolean, default=False)


class MPAttribute(Entity, Base):
    __tablename__ = 'mp_attributes'
    __table_args__ = (UniqueConstraint('tenant_id', 'provider', 'category_id', 'external_id'),)
    provider: Mapped[str] = mapped_column(String(10))
    category_id: Mapped[str] = mapped_column(String(100))
    external_id: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(500))
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    data: Mapped[dict] = mapped_column(J, default=dict)
    values_loaded: Mapped[bool] = mapped_column(Boolean, default=False)


class MPAttributeValue(Entity, Base):
    __tablename__ = 'mp_attribute_values'
    __table_args__ = (UniqueConstraint('tenant_id', 'provider', 'category_id', 'attribute_id', 'external_id'),)
    provider: Mapped[str] = mapped_column(String(10))
    category_id: Mapped[str] = mapped_column(String(100))
    attribute_id: Mapped[str] = mapped_column(String(100))
    external_id: Mapped[str] = mapped_column(String(100))
    value: Mapped[str] = mapped_column(String(2000))
