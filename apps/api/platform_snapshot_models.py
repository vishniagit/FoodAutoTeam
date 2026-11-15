"""Private durable read projections and their coalesced refresh requests."""
from datetime import datetime

from sqlalchemy import JSON, DateTime, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base

J = JSON().with_variant(JSONB(), 'postgresql')


class PlatformReadSnapshot(Base):
    __tablename__ = 'platform_read_snapshots'
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), primary_key=True)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    subject: Mapped[str] = mapped_column(String(200))
    access_key: Mapped[str] = mapped_column(String(64))
    params: Mapped[dict] = mapped_column(J)
    payload: Mapped[dict | None] = mapped_column(J, nullable=True)
    watermark: Mapped[str | None] = mapped_column(String(64), nullable=True)
    computed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        Index('ix_platform_snapshot_subject_time', 'tenant_id', 'subject', 'computed_at'),
    )
