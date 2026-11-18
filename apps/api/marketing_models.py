"""Marketing records independent of the cash ledger and marketplace APIs."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, JSON, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity


class MarketingCreator(Entity, Base):
    __tablename__ = 'marketing_creators'
    __table_args__ = (UniqueConstraint('tenant_id', 'name', 'platform', name='uq_marketing_creator'),)

    name: Mapped[str] = mapped_column(String(300))
    platform: Mapped[str] = mapped_column(String(20))
    url: Mapped[str] = mapped_column(String(1000), default='')
    audience: Mapped[int | None]
    contact: Mapped[str] = mapped_column(String(500), default='')
    note: Mapped[str] = mapped_column(String(4000), default='')
    aliases: Mapped[list[str]] = mapped_column(JSON, default=list)
    archived: Mapped[bool] = mapped_column(default=False)
    version: Mapped[int] = mapped_column(default=1)


class MarketingPlacement(Entity, Base):
    __tablename__ = 'marketing_placements'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'source_expense_id', name='uq_marketing_import_source'),
        Index('ix_marketing_placement_plan', 'tenant_id', 'planned_on'),
    )

    creator_id: Mapped[str] = mapped_column(ForeignKey('marketing_creators.id'))
    title: Mapped[str] = mapped_column(String(300))
    format: Mapped[str] = mapped_column(String(20))
    planned_on: Mapped[date]
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20))
    planned_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    erid: Mapped[str | None] = mapped_column(String(200))
    reach: Mapped[int | None]
    views: Mapped[int | None]
    note: Mapped[str] = mapped_column(String(4000), default='')
    created_by: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(default=1)
    source_expense_id: Mapped[str | None]


class MarketingPlacementItem(Base):
    __tablename__ = 'marketing_placement_items'

    placement_id: Mapped[str] = mapped_column(ForeignKey('marketing_placements.id'), primary_key=True)
    sku_id: Mapped[str] = mapped_column(primary_key=True)
    providers: Mapped[list[str]] = mapped_column(JSON)


class MarketingExpenseLink(Base):
    __tablename__ = 'marketing_expense_links'
    __table_args__ = (CheckConstraint('amount_share > 0', name='ck_marketing_expense_share'),
                      Index('ix_marketing_expense_placement', 'placement_id'))

    opex_entry_id: Mapped[str] = mapped_column(primary_key=True)
    placement_id: Mapped[str] = mapped_column(ForeignKey('marketing_placements.id'), primary_key=True)
    amount_share: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    matched_by: Mapped[str] = mapped_column(String(20))
    created_by: Mapped[str] = mapped_column(String(200))


class MarketingDismissal(Base):
    __tablename__ = 'marketing_dismissals'

    opex_entry_id: Mapped[str] = mapped_column(primary_key=True)
    placement_id: Mapped[str] = mapped_column(ForeignKey('marketing_placements.id'), primary_key=True)


class ShortLink(Entity, Base):
    __tablename__ = 'short_links'
    __table_args__ = (
        UniqueConstraint('code', name='uq_short_link_code'),
        Index('uq_short_link_auto_placement', 'tenant_id', 'placement_id', 'provider', 'sku_id', unique=True,
              sqlite_where=text('placement_id IS NOT NULL AND auto'),
              postgresql_where=text('placement_id IS NOT NULL AND auto')),
        Index('uq_short_link_auto_catalog', 'tenant_id', 'provider', 'sku_id', unique=True,
              sqlite_where=text('placement_id IS NULL AND auto'),
              postgresql_where=text('placement_id IS NULL AND auto')),
        Index('ix_short_link_placement', 'placement_id'),
    )

    code: Mapped[str] = mapped_column(String(8))
    provider: Mapped[str] = mapped_column(String(10))
    sku_id: Mapped[str]
    external_sku: Mapped[str] = mapped_column(String(120))
    target_url: Mapped[str] = mapped_column(String(500))
    placement_id: Mapped[str | None] = mapped_column(ForeignKey('marketing_placements.id'))
    label: Mapped[str] = mapped_column(String(300), default='')
    auto: Mapped[bool] = mapped_column(default=False)
    active: Mapped[bool] = mapped_column(default=True)
    deactivated_by_user: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(default=1)


class ShortLinkClick(Entity, Base):
    __tablename__ = 'short_link_clicks'
    __table_args__ = (Index('ix_short_click_link_day', 'link_id', 'day'),
                      Index('ix_short_click_day', 'day'))

    link_id: Mapped[str] = mapped_column(ForeignKey('short_links.id'))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    day: Mapped[date]
    referrer_host: Mapped[str | None] = mapped_column(String(253))
    device: Mapped[str] = mapped_column(String(10))
    visitor_hash: Mapped[str] = mapped_column(String(64))
    is_bot: Mapped[bool]


class ShortLinkDay(Base):
    __tablename__ = 'short_link_days'

    link_id: Mapped[str] = mapped_column(ForeignKey('short_links.id'), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    clicks: Mapped[int] = mapped_column(default=0)
    unique_visitors: Mapped[int] = mapped_column(default=0)
    bot_clicks: Mapped[int] = mapped_column(default=0)
    last_click_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MarketingDailyRun(Base):
    __tablename__ = 'marketing_daily_runs'

    tenant_id: Mapped[str] = mapped_column(primary_key=True)
    day: Mapped[date]
