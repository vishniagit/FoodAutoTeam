"""Durable decisions, reservations and evidence for the operating autopilot."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Boolean, Date, DateTime, Integer, JSON, Numeric, String, UniqueConstraint, Index, text, event, DDL
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class AutopilotControl(Entity, Base):
    __tablename__ = 'autopilot_controls'
    __table_args__ = (UniqueConstraint('tenant_id'),)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    daily_budget: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)


class AutopilotPolicy(Entity, Base):
    __tablename__ = 'autopilot_policies'
    __table_args__ = (UniqueConstraint('tenant_id', 'kind', 'provider'),)
    kind: Mapped[str] = mapped_column(String(30))
    provider: Mapped[str] = mapped_column(String(10))
    mode: Mapped[str] = mapped_column(String(20), default='observe')
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    creator: Mapped[str] = mapped_column(String(200))
    actor_roles: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    configuration_version: Mapped[int] = mapped_column(Integer, default=1)
    observed_since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observation_days: Mapped[list] = mapped_column(JSON, default=list)
    cursor: Mapped[str] = mapped_column(String(100), default='')
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_result: Mapped[dict] = mapped_column(JSON, default=dict)


class AutopilotEconomics(Entity, Base):
    __tablename__ = 'autopilot_economics'
    __table_args__ = (UniqueConstraint('tenant_id', 'sku_id', 'provider'),)
    sku_id: Mapped[str] = mapped_column(String)
    provider: Mapped[str] = mapped_column(String(10))
    # Cost per INTERNAL unit. Fixed expenses below are per marketplace offer.
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    logistics: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    storage: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    fees_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    ads_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    returns_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    tax_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    valid_from: Mapped[date] = mapped_column(Date)
    valid_until: Mapped[date] = mapped_column(Date)
    source_ref: Mapped[str] = mapped_column(String(1000))
    confirmed_by: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1)


class AutopilotAction(Entity, Base):
    __tablename__ = 'autopilot_actions'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'request_key'),
        Index('ix_autopilot_actions_due', 'status', 'next_attempt_at'),
        Index('ix_autopilot_actions_page', 'tenant_id', 'created_at', 'id'),
        Index('uq_autopilot_active_target', 'tenant_id', 'kind', 'target_ref', unique=True,
              sqlite_where=text("status IN ('queued','running','verifying','uncertain')"),
              postgresql_where=text("status IN ('queued','running','verifying','uncertain')")),
    )
    policy_id: Mapped[str] = mapped_column(String)
    policy_version: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(30))
    provider: Mapped[str] = mapped_column(String(10))
    target_ref: Mapped[str] = mapped_column(String(300))
    sku_id: Mapped[str | None] = mapped_column(String, nullable=True)
    account_id: Mapped[str | None] = mapped_column(String, nullable=True)
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(30), default='observed')
    reason: Mapped[str] = mapped_column(String(100))
    source_hash: Mapped[str] = mapped_column(String(64))
    source_snapshot: Mapped[dict] = mapped_column(JSON)
    payload: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    request_key: Mapped[str] = mapped_column(String(120))
    approved_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    reserved_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0)
    reserved_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AutopilotEvidence(Entity, Base):
    __tablename__ = 'autopilot_evidence'
    __table_args__ = (Index('ix_autopilot_evidence_action', 'tenant_id', 'action_id', 'created_at', 'id'),)
    action_id: Mapped[str] = mapped_column(String)
    event: Mapped[str] = mapped_column(String(60))
    actor: Mapped[str] = mapped_column(String(200))
    snapshot: Mapped[dict] = mapped_column(JSON)


class AutopilotFinanceEntry(Entity, Base):
    __tablename__ = 'autopilot_finance_entries'
    __table_args__ = (UniqueConstraint('tenant_id', 'fact_id', 'fact_revision', 'policy_version', 'component_key'),)
    fact_id: Mapped[str] = mapped_column(String)
    fact_revision: Mapped[int] = mapped_column(Integer)
    policy_id: Mapped[str] = mapped_column(String)
    policy_version: Mapped[int] = mapped_column(Integer)
    component_key: Mapped[str] = mapped_column(String(100))
    account_id: Mapped[str] = mapped_column(String)
    sku_id: Mapped[str | None] = mapped_column(String, nullable=True)
    day: Mapped[date] = mapped_column(Date)
    article: Mapped[str] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    source_hash: Mapped[str] = mapped_column(String(64))


def immutable(*_):
    raise ValueError('Autopilot evidence is append-only')


for model in (AutopilotEvidence, AutopilotFinanceEntry):
    event.listen(model, 'before_update', immutable)
    event.listen(model, 'before_delete', immutable)
    name = model.__tablename__
    for verb in ('UPDATE', 'DELETE'):
        event.listen(model.__table__, 'after_create', DDL(
            f"CREATE TRIGGER {name}_no_{verb.lower()} BEFORE {verb} ON {name} BEGIN SELECT RAISE(ABORT,'Autopilot evidence is append-only'); END").execute_if(dialect='sqlite'))
    event.listen(model.__table__, 'after_create', DDL(
        f"CREATE FUNCTION guard_{name}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Autopilot evidence is append-only'; END $$").execute_if(dialect='postgresql'))
    event.listen(model.__table__, 'after_create', DDL(
        f'CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION guard_{name}()').execute_if(dialect='postgresql'))
