"""Opt-in role schedules and immutable internal aggregate deliveries."""
from datetime import datetime
from sqlalchemy import Boolean, DateTime, event, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class DigestSchedule(Entity, Base):
    __tablename__ = 'digest_schedules'
    __table_args__ = (UniqueConstraint('tenant_id', 'role'),)
    role: Mapped[str] = mapped_column(String(40))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    daily_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    weekly_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    timezone: Mapped[str] = mapped_column(String(40), default='Europe/Moscow')
    daily_minute: Mapped[int] = mapped_column(Integer, default=540)
    daily_weekdays_mask: Mapped[int] = mapped_column(Integer, default=31)
    weekly_weekday: Mapped[int] = mapped_column(Integer, default=0)
    weekly_minute: Mapped[int] = mapped_column(Integer, default=540)
    version: Mapped[int] = mapped_column(Integer, default=1)


class DigestDelivery(Entity, Base):
    __tablename__ = 'digest_deliveries'
    __table_args__ = (UniqueConstraint('tenant_id', 'role', 'frequency', 'window_key', name='uq_digest_window'), Index('ix_digest_delivery_role_asof', 'tenant_id', 'role', 'as_of', 'id'))
    role: Mapped[str] = mapped_column(String(40))
    policy_id: Mapped[str] = mapped_column(String)
    policy_version: Mapped[int] = mapped_column(Integer)
    frequency: Mapped[str] = mapped_column(String(10))
    window_key: Mapped[str] = mapped_column(String(20))
    timezone: Mapped[str] = mapped_column(String(40))
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    counts: Mapped[dict] = mapped_column(JSON)
    links: Mapped[list] = mapped_column(JSON)
    financials: Mapped[dict] = mapped_column(JSON)
    sections: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    scope_hash: Mapped[str] = mapped_column(String(64))
    source_hash: Mapped[str] = mapped_column(String(64))
    notification_id: Mapped[str] = mapped_column(String)


def immutable(*_):
    raise ValueError('Digest deliveries are append-only')


event.listen(DigestDelivery, 'before_update', immutable)
event.listen(DigestDelivery, 'before_delete', immutable)
