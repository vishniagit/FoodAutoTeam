"""Additive operating data. Identity never depends on a rotating API secret."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import column, JSON, Boolean, Date, DateTime, Integer, Numeric, String, UniqueConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class MarketplaceAccount(Entity, Base):
    __tablename__ = 'marketplace_accounts'
    __table_args__ = (UniqueConstraint('tenant_id', 'provider', 'account_key', name='uq_marketplace_account'),)
    provider: Mapped[str] = mapped_column(String(10))
    account_key: Mapped[str] = mapped_column(String(120))
    label: Mapped[str] = mapped_column(String(200))
    secret_ref: Mapped[str] = mapped_column(String(100))
    next_request_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MarketplaceStream(Entity, Base):
    __tablename__ = 'marketplace_sync_streams'
    __table_args__ = (UniqueConstraint('tenant_id', 'account_id', 'kind', name='uq_marketplace_stream'),)
    account_id: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String(20))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    interval_minutes: Mapped[int] = mapped_column(Integer)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_request_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(String(500))
    error_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    promo_state: Mapped[dict | None] = mapped_column(JSON)
    connection_task_id: Mapped[str | None] = mapped_column(String)
    connection_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MarketplaceJob(Entity, Base):
    __tablename__ = 'marketplace_sync_jobs'
    __table_args__ = (Index('ix_marketplace_jobs_due', 'status', 'next_attempt_at'),
        Index('ix_marketplace_jobs_tenant_updated', 'tenant_id', column('updated_at').desc()),
        Index('uq_marketplace_active_job', 'tenant_id', 'stream_id', unique=True,
              sqlite_where=text("status IN ('queued','running','retry')"),
              postgresql_where=text("status IN ('queued','running','retry')")),)
    account_id: Mapped[str] = mapped_column(String)
    stream_id: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String(20))
    since: Mapped[date] = mapped_column(Date)
    until: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default='queued')
    checkpoint: Mapped[dict] = mapped_column(JSON, default=dict)
    pages: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(String(500))


class MarketplacePage(Entity, Base):
    __tablename__ = 'marketplace_sync_pages'
    __table_args__ = (UniqueConstraint('tenant_id', 'job_id', 'number', name='uq_marketplace_page'),)
    job_id: Mapped[str] = mapped_column(String)
    number: Mapped[int] = mapped_column(Integer)
    request_cursor: Mapped[dict] = mapped_column(JSON)
    next_cursor: Mapped[dict] = mapped_column(JSON)
    payload: Mapped[list] = mapped_column(JSON)
    payload_hash: Mapped[str] = mapped_column(String(64))


class MarketplaceOffer(Entity, Base):
    __tablename__ = 'marketplace_offers'
    __table_args__ = (UniqueConstraint('tenant_id', 'account_id', 'external_sku', name='uq_marketplace_offer'),
                      Index('ix_marketplace_offer_tenant_sku', 'tenant_id', 'sku_id'),
                      Index('ix_marketplace_offer_product', 'tenant_id', 'account_id', 'product_id'))
    account_id: Mapped[str] = mapped_column(String)
    external_sku: Mapped[str] = mapped_column(String(120))
    product_id: Mapped[str | None] = mapped_column(String(120))
    article: Mapped[str] = mapped_column(String(200), default='')
    name: Mapped[str] = mapped_column(String(500), default='')
    barcodes: Mapped[list] = mapped_column(JSON, default=list)
    sku_id: Mapped[str | None] = mapped_column(String)
    unit_factor: Mapped[int | None] = mapped_column(Integer)
    packaging: Mapped[str | None] = mapped_column(String(20))
    confirmed_by: Mapped[str | None] = mapped_column(String)
    version: Mapped[int] = mapped_column(Integer, default=1)


class MarketplaceFact(Entity, Base):
    __tablename__ = 'marketplace_facts'
    __table_args__ = (UniqueConstraint('tenant_id', 'account_id', 'kind', 'source_id', name='uq_marketplace_fact'),
                     Index('ix_marketplace_fact_period', 'tenant_id', 'kind', 'day', 'account_id'),
                     Index('ix_marketplace_facts_tenant_updated', 'tenant_id', column('updated_at').desc()),
                     Index('ix_marketplace_fact_identity_period','tenant_id','account_id','external_sku','kind','day'))
    account_id: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String(20))
    source_id: Mapped[str] = mapped_column(String(250))
    external_sku: Mapped[str] = mapped_column(String(120))
    day: Mapped[date] = mapped_column(Date)
    category: Mapped[str] = mapped_column(String(60))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    quantity: Mapped[int | None] = mapped_column(Integer)
    warehouse: Mapped[str | None] = mapped_column(String(200))
    raw: Mapped[dict] = mapped_column(JSON)
    payload_hash: Mapped[str] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    normalizer_version: Mapped[str] = mapped_column(String(80), default='', server_default='')
    job_id: Mapped[str] = mapped_column(String)


class MarketplacePromoItem(Entity, Base):
    __tablename__ = 'marketplace_promo_items'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'account_id', 'provider', 'promo_id', 'external_sku', name='uq_marketplace_promo_item'),
        Index('ix_marketplace_promo_side', 'tenant_id', 'account_id', 'provider', 'promo_id', 'in_action'),
    )
    account_id: Mapped[str] = mapped_column(String)
    provider: Mapped[str] = mapped_column(String(10))
    promo_id: Mapped[str] = mapped_column(String(120))
    # Identity issued by the source: WB nmID or Ozon product_id.
    external_sku: Mapped[str] = mapped_column(String(120))
    in_action: Mapped[bool] = mapped_column(Boolean)
    price: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    plan_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    discount: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    plan_discount: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    promo_type: Mapped[str] = mapped_column(String(60))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    raw: Mapped[dict] = mapped_column(JSON)


class MarketplaceExpenseImport(Entity, Base):
    __tablename__ = 'marketplace_expense_imports'
    __table_args__ = (UniqueConstraint('tenant_id', 'source_key', name='uq_marketplace_expense_source'),)
    source_key: Mapped[str] = mapped_column(String(120))
    source_note: Mapped[str] = mapped_column(String(2000))
    since: Mapped[date] = mapped_column(Date)
    until: Mapped[date] = mapped_column(Date)
    payload: Mapped[dict] = mapped_column(JSON)
    payload_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default='draft')
    version: Mapped[int] = mapped_column(Integer, default=1)
    confirmed_by: Mapped[str | None] = mapped_column(String)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MarketplaceSnapshot(Entity, Base):
    """Complete successful observations; never inferred from today's facts."""
    __tablename__ = 'marketplace_snapshots'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'job_id', name='uq_marketplace_snapshot_job'),
        Index('ix_marketplace_snapshot_period', 'tenant_id', 'account_id', 'kind', 'captured_at'),
    )
    account_id: Mapped[str] = mapped_column(String)
    job_id: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String(20))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSON)

# Source pages are immutable evidence; confirmed imports cannot be overwritten.
from sqlalchemy import DDL, event
for verb in ('UPDATE', 'DELETE'):
    event.listen(MarketplacePage.__table__, 'after_create', DDL(
        f"CREATE TRIGGER marketplace_pages_no_{verb.lower()} BEFORE {verb} ON marketplace_sync_pages BEGIN SELECT RAISE(ABORT,'Marketplace source pages are append-only'); END").execute_if(dialect='sqlite'))
    event.listen(MarketplaceExpenseImport.__table__, 'after_create', DDL(
        f"CREATE TRIGGER marketplace_expenses_no_{verb.lower()} BEFORE {verb} ON marketplace_expense_imports WHEN OLD.status='confirmed' BEGIN SELECT RAISE(ABORT,'Confirmed expenses are immutable'); END").execute_if(dialect='sqlite'))
event.listen(MarketplacePage.__table__, 'after_create', DDL("CREATE FUNCTION guard_marketplace_pages() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Marketplace source pages are append-only'; END $$").execute_if(dialect='postgresql'))
event.listen(MarketplacePage.__table__, 'after_create', DDL('CREATE TRIGGER marketplace_pages_immutable BEFORE UPDATE OR DELETE ON marketplace_sync_pages FOR EACH ROW EXECUTE FUNCTION guard_marketplace_pages()').execute_if(dialect='postgresql'))
event.listen(MarketplaceExpenseImport.__table__, 'after_create', DDL("CREATE FUNCTION guard_marketplace_expenses() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF OLD.status='confirmed' THEN RAISE EXCEPTION 'Confirmed expenses are immutable'; END IF; IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW; END $$").execute_if(dialect='postgresql'))
event.listen(MarketplaceExpenseImport.__table__, 'after_create', DDL('CREATE TRIGGER marketplace_expenses_immutable BEFORE UPDATE OR DELETE ON marketplace_expense_imports FOR EACH ROW EXECUTE FUNCTION guard_marketplace_expenses()').execute_if(dialect='postgresql'))
