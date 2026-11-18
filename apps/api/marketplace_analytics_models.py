"""Daily stock projection and tenant-scoped Team View reports."""
from datetime import date, datetime
from sqlalchemy import Boolean, Date, DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity
from .report_models import J


class MarketplaceStockDay(Entity, Base):
    __tablename__ = 'marketplace_stock_days'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'account_id', 'offer_key', 'day', name='uq_marketplace_stock_day'),
        Index('ix_marketplace_stock_days_period', 'tenant_id', 'provider', 'day'),
    )
    account_id: Mapped[str] = mapped_column(String)
    provider: Mapped[str] = mapped_column(String(10))
    offer_key: Mapped[str] = mapped_column(String(200))
    sku_id: Mapped[str | None] = mapped_column(String)
    day: Mapped[date] = mapped_column(Date)
    stock_end: Mapped[int] = mapped_column(Integer)
    in_stock: Mapped[bool] = mapped_column(Boolean)


class MarketplaceAnalyticsSnapshot(Entity, Base):
    __tablename__ = 'marketplace_analytics_snapshots'
    __table_args__ = (UniqueConstraint('tenant_id', 'provider', 'snapshot_date', 'view', name='uq_marketplace_analytics_snapshot'),)
    provider: Mapped[str] = mapped_column(String(10))
    snapshot_date: Mapped[date] = mapped_column(Date)
    view: Mapped[str] = mapped_column(String(24))
    rows: Mapped[list] = mapped_column(J)
    summary: Mapped[dict] = mapped_column(J)
    params_version: Mapped[int] = mapped_column(Integer)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MarketplaceAnalyticsControl(Entity, Base):
    __tablename__ = 'marketplace_analytics_controls'
    __table_args__ = (UniqueConstraint('tenant_id', 'provider', name='uq_marketplace_analytics_control'),)
    provider: Mapped[str] = mapped_column(String(10))
    sheet_id: Mapped[str] = mapped_column(String(120))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(Integer, default=1)
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_stock_day: Mapped[date | None] = mapped_column(Date)
