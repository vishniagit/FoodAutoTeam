"""Own warehouse stock snapshots from 1C: one snapshot per load, rows per warehouse and article."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import JSON, BigInteger, Date, DateTime, Index, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class WarehouseStockSnapshot(Entity, Base):
    __tablename__ = 'warehouse_stock_snapshots'
    __table_args__ = (Index('ix_warehouse_stock_snapshots_tenant_as_of', 'tenant_id', 'as_of'),)
    as_of: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(255), default='')
    payload_hash: Mapped[str] = mapped_column(String(64))
    row_count: Mapped[int] = mapped_column(Integer)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 3))
    author: Mapped[str] = mapped_column(String(200))
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class FulfillmentDecision(Entity, Base):
    """Reviewable article links and kit recipes; only accepted decisions are effective."""
    __tablename__ = 'fulfillment_decisions'
    __table_args__ = (UniqueConstraint('tenant_id', 'kind', 'code', name='uq_ff_decision'),)
    kind: Mapped[str] = mapped_column(String(20))
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(500))
    confidence: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30))
    explanation: Mapped[str] = mapped_column(String(4000), default='')
    source: Mapped[str] = mapped_column(String(2000))
    proposal: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    decided_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


class WarehouseStockRow(Entity, Base):
    __tablename__ = 'warehouse_stock_rows'
    snapshot_id: Mapped[str] = mapped_column(String, index=True)
    warehouse: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(500), default='')
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3))


class IntegrationKey(Entity, Base):
    """A key an outside system (1C) sends in X-Integration-Key. Only its SHA-256 is kept; one active key per system."""
    __tablename__ = 'integration_keys'
    __table_args__ = (UniqueConstraint('key_hash'),)
    system: Mapped[str] = mapped_column(String(40))
    key_hash: Mapped[str] = mapped_column(String(64))
    prefix: Mapped[str] = mapped_column(String(12))
    created_by: Mapped[str] = mapped_column(String(200))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OnecStockSettings(Entity, Base):
    """Receipt heartbeat and editable freshness limits; snapshot history stays immutable."""
    __tablename__ = 'onec_stock_settings'
    __table_args__ = (UniqueConstraint('tenant_id', name='uq_onec_stock_settings_tenant'),)
    warning_hours: Mapped[int] = mapped_column(Integer, default=24)
    task_hours: Mapped[int] = mapped_column(Integer, default=48)
    notification_role: Mapped[str] = mapped_column(String(40), default='buyer', server_default='buyer')
    version: Mapped[int] = mapped_column(Integer, default=1)
    last_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    excluded_warehouses: Mapped[list] = mapped_column(JSON, default=list, server_default='[]')


class OnecStockAttempt(Entity, Base):
    """Bounded receiver diagnostics. Unknown credentials have no tenant."""
    __tablename__ = 'onec_stock_attempts'
    __table_args__ = (Index('ix_onec_attempts_scope_time', 'tenant_id', 'created_at', 'id'),)
    tenant_id: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[int] = mapped_column(Integer)
    code: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(String(300))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    row_count: Mapped[int | None] = mapped_column(Integer)
    as_of: Mapped[date | None] = mapped_column(Date)
    key_prefix: Mapped[str | None] = mapped_column(String(12))


class InventoryExpectedMovement(Entity, Base):
    """Local documents awaiting explicit reconciliation with a full 1C snapshot.

    A snapshot has no document identifiers, so time alone cannot acknowledge it.
    These rows never change SKU.stock or disappear on a repeated snapshot.
    """
    __tablename__ = 'inventory_expected_movements'
    __table_args__ = (UniqueConstraint('tenant_id', 'kind', 'reference'),)
    sku_id: Mapped[str] = mapped_column(String, index=True)
    kind: Mapped[str] = mapped_column(String(40))
    reference: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer)
    snapshot_id: Mapped[str | None] = mapped_column(String, nullable=True)
    accounted_snapshot_id: Mapped[str | None] = mapped_column(String, nullable=True)
    accounted_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
