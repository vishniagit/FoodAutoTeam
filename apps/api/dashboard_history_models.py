"""Immutable personal aggregate observations; business objects are not copied."""
from datetime import date, datetime
from sqlalchemy import Date, DateTime, Index, JSON, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class DashboardSnapshot(Entity, Base):
    __tablename__ = 'dashboard_snapshots'
    __table_args__ = (UniqueConstraint('tenant_id', 'actor', 'idempotency_key', name='uq_dashboard_snapshot_key'),
        Index('ix_dashboard_scope_asof', 'tenant_id', 'actor', 'scope_hash', 'as_of', 'id'))
    actor: Mapped[str] = mapped_column(String(200))
    roles: Mapped[list] = mapped_column(JSON)
    permissions: Mapped[list] = mapped_column(JSON)
    scope_hash: Mapped[str] = mapped_column(String(64))
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    payload: Mapped[dict] = mapped_column(JSON)
    source_hash: Mapped[str] = mapped_column(String(64))
    request_hash: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(100))


@event.listens_for(DashboardSnapshot, 'before_update')
@event.listens_for(DashboardSnapshot, 'before_delete')
def immutable_snapshot(_mapper, _connection, _target):
    raise ValueError('Dashboard snapshot is immutable; save a new observation')
