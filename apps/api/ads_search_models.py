"""Facts whose natural keys include an unbounded marketplace search phrase."""
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Index, JSON, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity


class MarketplaceAdCluster(Entity, Base):
    __tablename__ = 'marketplace_ad_clusters'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'account_id', 'campaign_id', 'external_sku', 'day', 'phrase_key',
                         name='uq_marketplace_ad_cluster'),
        Index('ix_marketplace_ad_clusters_window', 'tenant_id', 'account_id', 'day'),
    )
    account_id: Mapped[str] = mapped_column(String)
    campaign_id: Mapped[str] = mapped_column(String(120))
    external_sku: Mapped[str] = mapped_column(String(120))
    day: Mapped[date] = mapped_column(Date)
    phrase_key: Mapped[str] = mapped_column(String(64))
    phrase: Mapped[str] = mapped_column(Text)
    spend: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    metrics: Mapped[dict] = mapped_column(JSON)
    job_id: Mapped[str] = mapped_column(String)


class MarketplaceSearchQuery(Entity, Base):
    __tablename__ = 'marketplace_search_queries'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'account_id', 'external_sku', 'grain', 'since', 'until', 'phrase_key',
                         name='uq_marketplace_search_query'),
        Index('ix_marketplace_search_queries_window', 'tenant_id', 'account_id', 'grain', 'until', 'external_sku'),
    )
    account_id: Mapped[str] = mapped_column(String)
    external_sku: Mapped[str] = mapped_column(String(120))
    grain: Mapped[str] = mapped_column(String(6))
    since: Mapped[date] = mapped_column(Date)
    until: Mapped[date] = mapped_column(Date)
    phrase_key: Mapped[str] = mapped_column(String(64))
    phrase: Mapped[str] = mapped_column(Text)
    metrics: Mapped[dict] = mapped_column(JSON)
    job_id: Mapped[str] = mapped_column(String)
