from datetime import date
from sqlalchemy import Date, Index, Integer, JSON, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class ContentExperiment(Entity, Base):
    __tablename__ = 'content_experiments'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'idempotency_key'),
        Index('uq_active_content_experiment', 'tenant_id', 'sku_id', 'channel', unique=True,
            sqlite_where=text("status IN ('draft', 'running')"),
            postgresql_where=text("status IN ('draft', 'running')")),
    )
    sku_id: Mapped[str] = mapped_column(String)
    channel: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    idempotency_key: Mapped[str] = mapped_column(String(120))
    request_hash: Mapped[str] = mapped_column(String(64))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    minimum_impressions: Mapped[int] = mapped_column(Integer)
    variants: Mapped[list] = mapped_column(JSON)
    observations: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default='draft')
    winner: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reason: Mapped[str] = mapped_column(String(2000), default='')
    version: Mapped[int] = mapped_column(Integer, default=1)
