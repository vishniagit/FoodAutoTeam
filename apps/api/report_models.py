"""P9 materialized facts and versioned, tenant-owned report documents."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import column, JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity

J = JSON().with_variant(JSONB(), 'postgresql')
FACT_METRICS = ('revenue', 'units', 'orders', 'orders_units', 'returns', 'returns_amount', 'commission',
                'logistics', 'storage', 'acquiring', 'ads', 'other_mp_costs', 'cogs', 'profit_known', 'revenue_operational')
BITS = {key: 1 << i for i, key in enumerate(FACT_METRICS)}


class FactSKUDay(Entity, Base):
    __tablename__ = 'fact_sku_day'
    day: Mapped[date] = mapped_column(Date)
    provider: Mapped[str] = mapped_column(String(10))
    account_id: Mapped[str] = mapped_column(String)
    sku_id: Mapped[str | None] = mapped_column(String, nullable=True)
    offer: Mapped[str] = mapped_column(String(120), default='')
    grain: Mapped[str] = mapped_column(String(20))
    seller_units: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    seller_amount: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    buyer_amount: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    complete_mask: Mapped[int] = mapped_column(BigInteger, default=0)
    completeness: Mapped[dict] = mapped_column(J, default=dict)
    source: Mapped[dict] = mapped_column(J, default=dict)
    for _metric in FACT_METRICS:
        locals()[_metric] = mapped_column(Numeric(24, 6), nullable=True)
    __table_args__ = (
        UniqueConstraint('tenant_id', 'day', 'account_id', 'offer', name='uq_fact_sku_day_grain'),
        Index('ix_fact_sku_day_tenant_updated', 'tenant_id', column('updated_at').desc()),
        Index('ix_fact_tenant_day', 'tenant_id', 'day'),
        Index('ix_fact_tenant_provider_day', 'tenant_id', 'provider', 'day'),
        Index('ix_fact_tenant_sku_day', 'tenant_id', 'sku_id', 'day'),
    )


class SavedReport(Entity, Base):
    __tablename__ = 'saved_reports_v3'
    name: Mapped[str] = mapped_column(String(200))
    owner: Mapped[str] = mapped_column(String(200))
    acl: Mapped[dict] = mapped_column(J, default=dict)
    query: Mapped[dict] = mapped_column(J)
    kind: Mapped[str] = mapped_column(String(20), default='table')
    version: Mapped[int] = mapped_column(Integer, default=1)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Dashboard(Entity, Base):
    __tablename__ = 'dashboards_v3'
    name: Mapped[str] = mapped_column(String(200))
    owner: Mapped[str] = mapped_column(String(200))
    acl: Mapped[dict] = mapped_column(J, default=dict)
    widgets: Mapped[list] = mapped_column(J, default=list)
    settings: Mapped[dict | None] = mapped_column(J, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReportSchedule(Entity, Base):
    __tablename__ = 'report_schedules_v3'
    report_id: Mapped[str] = mapped_column(ForeignKey('saved_reports_v3.id'))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    settings: Mapped[dict] = mapped_column(J)
    authority: Mapped[dict] = mapped_column(J)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (UniqueConstraint('tenant_id', 'report_id', name='uq_report_schedule'),)


class ReportDelivery(Entity, Base):
    __tablename__ = 'report_deliveries_v3'
    report_id: Mapped[str] = mapped_column(ForeignKey('saved_reports_v3.id'))
    occurrence: Mapped[date] = mapped_column(Date)
    target: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default='claimed')
    error: Mapped[str | None] = mapped_column(String(64), nullable=True)
    __table_args__ = (UniqueConstraint('tenant_id', 'report_id', 'occurrence', 'target', name='uq_report_delivery_slot'),)


class ReportQuestion(Entity, Base):
    """A user's natural-language report question (nl_report_query subject). Private to its owner."""
    __tablename__ = 'report_questions_v3'
    __table_args__ = (UniqueConstraint('tenant_id', 'request_key', name='uq_report_question_key'),)
    owner: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(String(500))
    request_key: Mapped[str] = mapped_column(String(64))
