"""Operational domains, imported source data and durable events."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, Numeric, String, UniqueConstraint, LargeBinary, text, Index, CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class Employee(Entity, Base):
    __tablename__ = 'employees'
    __table_args__ = (UniqueConstraint('tenant_id', 'subject'),)
    name: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str | None] = mapped_column(String(200), nullable=True)
    roles: Mapped[list] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class ProductLink(Entity, Base):
    __tablename__ = 'product_links'
    __table_args__ = (UniqueConstraint('tenant_id', 'system', 'account', 'external_id'), UniqueConstraint('tenant_id', 'sku_id', 'system', 'account'))
    sku_id: Mapped[str] = mapped_column(String, index=True)
    system: Mapped[str] = mapped_column(String)
    account: Mapped[str] = mapped_column(String)
    external_id: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default='suggested')
    confirmed_by: Mapped[str | None] = mapped_column(String)
    unit_factor: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=1, server_default='1')


class ProductPolicy(Entity, Base):
    __tablename__ = 'product_policies'
    __table_args__ = (UniqueConstraint('tenant_id', 'sku_id'),)
    sku_id: Mapped[str] = mapped_column(String)
    price_floor: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    price_ceiling: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    min_margin_pct: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=20)
    max_drr_pct: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=15)
    max_price_step_pct: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=10)
    lead_days: Mapped[int] = mapped_column(Integer, default=14)
    safety_days: Mapped[int] = mapped_column(Integer, default=7)
    shelf_life_days: Mapped[int] = mapped_column(Integer, default=180)
    is_marked: Mapped[bool | None] = mapped_column(Boolean)
    is_vet_controlled: Mapped[bool | None] = mapped_column(Boolean)


class BundleComponent(Entity, Base):
    __tablename__ = 'bundle_components'
    __table_args__ = (UniqueConstraint('tenant_id', 'bundle_id', 'component_id'),)
    bundle_id: Mapped[str] = mapped_column(String)
    component_id: Mapped[str] = mapped_column(String)
    quantity: Mapped[int] = mapped_column(Integer)


class IntegrationAccount(Entity, Base):
    __tablename__ = 'integration_accounts'
    __table_args__ = (UniqueConstraint('tenant_id', 'system', 'name'),)
    system: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)
    secret_ref: Mapped[str] = mapped_column(String)
    scopes: Mapped[list] = mapped_column(JSON, default=list)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String, default='unverified')


class ImportBatch(Entity, Base):
    __tablename__ = 'import_batches'
    __table_args__ = (UniqueConstraint('tenant_id', 'stream', 'source_key'),)
    stream: Mapped[str] = mapped_column(String)
    source_key: Mapped[str] = mapped_column(String)
    payload_hash: Mapped[str] = mapped_column(String)
    payload: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    row_count: Mapped[int] = mapped_column(Integer)


class OutboxEvent(Entity, Base):
    __tablename__ = 'outbox_events'
    event_type: Mapped[str] = mapped_column(String)
    payload: Mapped[dict] = mapped_column(JSON)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class SourceSnapshot(Entity, Base):
    __tablename__ = 'source_snapshots'
    __table_args__ = (UniqueConstraint('tenant_id', 'batch_id', 'payload_hash'),)
    batch_id: Mapped[str] = mapped_column(String)
    payload_hash: Mapped[str] = mapped_column(String)
    revision: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON)


class FinanceLine(Entity, Base):
    __tablename__ = 'finance_lines'
    __table_args__ = (UniqueConstraint('tenant_id', 'batch_id', 'source_id'),)
    batch_id: Mapped[str] = mapped_column(String, index=True)
    source_id: Mapped[str] = mapped_column(String)
    sku_id: Mapped[str | None] = mapped_column(String)
    day: Mapped[date] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(String)
    account: Mapped[str] = mapped_column(String)
    article: Mapped[str] = mapped_column(String)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    quantity: Mapped[int] = mapped_column(Integer, default=0)


class SalesDay(Entity, Base):
    __tablename__ = 'sales_days'
    __table_args__ = (UniqueConstraint('tenant_id', 'sku_id', 'channel', 'account', 'day'),)
    sku_id: Mapped[str] = mapped_column(String)
    channel: Mapped[str] = mapped_column(String)
    account: Mapped[str] = mapped_column(String)
    day: Mapped[date] = mapped_column(Date)
    units: Mapped[int] = mapped_column(Integer)
    stock: Mapped[int] = mapped_column(Integer)
    revenue: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    ad_spend: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0)
    clicks: Mapped[int] = mapped_column(Integer, default=0)


class Supplier(Entity, Base):
    __tablename__ = 'suppliers'
    __table_args__ = (UniqueConstraint('tenant_id', 'name'),)
    name: Mapped[str] = mapped_column(String(200))
    country: Mapped[str] = mapped_column(String(100))
    language: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String, default='found')
    lead_days: Mapped[int] = mapped_column(Integer)
    moq: Mapped[int] = mapped_column(Integer)
    pack_size: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Quote(Entity, Base):
    __tablename__ = 'supplier_quotes'
    supplier_id: Mapped[str] = mapped_column(String)
    sku_id: Mapped[str] = mapped_column(String)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    shipping: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    duties: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    tax: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    certification: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String)
    exchange_rate: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    rate_date: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(2000))


class PurchaseOrder(Entity, Base):
    __tablename__ = 'purchase_orders'
    conditions_basis: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}')
    supplier_id: Mapped[str] = mapped_column(String)
    sku_id: Mapped[str] = mapped_column(String)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    expected_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String, default='draft')
    version: Mapped[int] = mapped_column(Integer, default=1)
    approved_by: Mapped[str | None] = mapped_column(String)
    note: Mapped[str] = mapped_column(String(2000), default='')


class Receipt(Entity, Base):
    __tablename__ = 'receipts'
    quarantined: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text('false'))
    quarantine_reason: Mapped[str] = mapped_column(String(2000), default='', server_default='')
    version: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    order_id: Mapped[str] = mapped_column(String)
    remaining: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    received: Mapped[int] = mapped_column(Integer)
    defective: Mapped[int] = mapped_column(Integer)
    expires_on: Mapped[date] = mapped_column(Date)
    lot: Mapped[str] = mapped_column(String)
    note: Mapped[str] = mapped_column(String(2000))


class Review(Entity, Base):
    __tablename__ = 'reviews'
    __table_args__ = (UniqueConstraint('tenant_id', 'channel', 'source_id'),Index('ix_reviews_tenant_created_id','tenant_id','created_at','id'))
    source_id: Mapped[str] = mapped_column(String)
    channel: Mapped[str] = mapped_column(String)
    sku_id: Mapped[str] = mapped_column(String)
    text: Mapped[str] = mapped_column(String(4000))
    rating: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String, default='new')
    safety_flag: Mapped[bool] = mapped_column(Boolean)
    draft: Mapped[str] = mapped_column(String(4000), default='')
    version: Mapped[int] = mapped_column(Integer, default=1)


class Idea(Entity, Base):
    __tablename__ = 'ideas'
    __table_args__ = (Index('ix_ideas_tenant_created_id','tenant_id','created_at','id'),)
    title: Mapped[str] = mapped_column(String(200))
    concept: Mapped[str] = mapped_column(String(4000))
    price: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    cost: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    fees_pct: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    min_margin_pct: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    components: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String, default='draft')
    reason: Mapped[str] = mapped_column(String(2000), default='')
    version: Mapped[int] = mapped_column(Integer, default=1)
    committee_managed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text('false'))
    category: Mapped[str] = mapped_column(String(100), default='', server_default='')  # IR23: for market research
    audience: Mapped[str] = mapped_column(String(300), default='', server_default='')


class ContentCard(Entity, Base):
    __tablename__ = 'content_cards'
    __table_args__ = (Index('ix_content_cards_tenant_created_id','tenant_id','created_at','id'),)
    sku_id: Mapped[str] = mapped_column(String)
    channel: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(4000))
    facts: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String, default='draft')
    version: Mapped[int] = mapped_column(Integer, default=1)
    approved_by: Mapped[str | None] = mapped_column(String)


class QualityDocument(Entity, Base):
    __tablename__ = 'quality_documents'
    __table_args__ = (UniqueConstraint('tenant_id', 'sku_id', 'number'),)
    sku_id: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String)
    number: Mapped[str] = mapped_column(String(120))
    valid_from: Mapped[date] = mapped_column(Date)
    valid_until: Mapped[date] = mapped_column(Date)
    file_ref: Mapped[str] = mapped_column(String(500))


class CashEntry(Entity, Base):
    __tablename__ = 'cash_entries'
    day: Mapped[date] = mapped_column(Date)
    label: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    actual: Mapped[bool] = mapped_column(Boolean, default=False)


class ExternalChange(Entity, Base):
    __tablename__ = 'external_changes'
    __table_args__ = (UniqueConstraint('tenant_id', 'idempotency_key'),)
    idempotency_key: Mapped[str] = mapped_column(String)
    system: Mapped[str] = mapped_column(String)
    operation: Mapped[str] = mapped_column(String)
    object_ref: Mapped[str] = mapped_column(String)
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
    actor: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default='preview')


class InventoryIssue(Entity, Base):
    __tablename__ = 'inventory_issues'
    __table_args__ = (UniqueConstraint('tenant_id', 'reference'),)
    reference: Mapped[str] = mapped_column(String(120))
    sku_id: Mapped[str] = mapped_column(String)
    quantity: Mapped[int] = mapped_column(Integer)
    purpose: Mapped[str] = mapped_column(String(2000))
    allocations: Mapped[list] = mapped_column(JSON)
    actor: Mapped[str] = mapped_column(String)


class Customer(Entity, Base):
    __tablename__ = 'crm_customers'
    name: Mapped[str] = mapped_column(String(200))
    company: Mapped[str] = mapped_column(String(200), default='')
    email: Mapped[str] = mapped_column(String(200), default='')
    phone: Mapped[str] = mapped_column(String(60), default='')
    source: Mapped[str] = mapped_column(String(120), default='manual')
    note: Mapped[str] = mapped_column(String(4000), default='')
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Deal(Entity, Base):
    __tablename__ = 'crm_deals'
    customer_id: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    stage: Mapped[str] = mapped_column(String, default='new')
    owner_role: Mapped[str] = mapped_column(String)
    assignee_id: Mapped[str | None] = mapped_column(String, nullable=True)
    expected_on: Mapped[date] = mapped_column(Date)
    loss_reason: Mapped[str] = mapped_column(String(2000), default='')
    version: Mapped[int] = mapped_column(Integer, default=1)


class CRMActivity(Entity, Base):
    __tablename__ = 'crm_activities'
    deal_id: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String)
    text: Mapped[str] = mapped_column(String(4000))
    task_id: Mapped[str | None] = mapped_column(String, nullable=True)
    actor: Mapped[str] = mapped_column(String)


class BrandPreset(Entity, Base):
    __tablename__ = 'brand_presets'
    name: Mapped[str] = mapped_column(String(200))
    background: Mapped[str] = mapped_column(String(7))
    accent: Mapped[str] = mapped_column(String(7))
    text_color: Mapped[str] = mapped_column(String(7))
    font: Mapped[str] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer, default=1)


class DesignAsset(Entity, Base):
    __tablename__ = 'design_assets'
    sku_id: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String)
    rights: Mapped[str] = mapped_column(String(2000))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    creator: Mapped[str] = mapped_column(String)


class DesignProject(Entity, Base):
    __tablename__ = 'design_projects'
    sku_id: Mapped[str] = mapped_column(String)
    preset_id: Mapped[str] = mapped_column(String)
    source_asset_id: Mapped[str] = mapped_column(String)
    result_asset_id: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String(200))
    brief: Mapped[str] = mapped_column(String(4000))
    settings: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String, default='draft')
    approved_by: Mapped[str | None] = mapped_column(String)
    version: Mapped[int] = mapped_column(Integer, default=1)


class MarketplacePriceFloor(Base):
    """A channel-specific minimum per marketplace selling unit."""
    __tablename__ = 'marketplace_price_floors'
    __table_args__ = (CheckConstraint('amount > 0', name='ck_marketplace_price_floor_positive'),)
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    sku_id: Mapped[str] = mapped_column(ForeignKey('skus.id', ondelete='CASCADE'), primary_key=True)
    provider: Mapped[str] = mapped_column(String(10), primary_key=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
