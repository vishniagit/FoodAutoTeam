"""Durable financial link jobs, private immutable evidence and explicit item bindings."""
from datetime import datetime
from sqlalchemy import Boolean, DateTime, DDL, Index, Integer, JSON, String, UniqueConstraint, event, text
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class FinancialLinkedSource(Entity, Base):
    __tablename__ = 'finance_linked_sources'
    __table_args__ = (UniqueConstraint('tenant_id', 'provider', 'document_id', name='uq_finance_linked_document'),)
    provider: Mapped[str] = mapped_column(String(30), default='google_sheets')
    document_id: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(1000))
    name: Mapped[str] = mapped_column(String(200))
    owner_subject: Mapped[str] = mapped_column(String(200))
    owner_roles: Mapped[list] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    configuration: Mapped[dict] = mapped_column(JSON)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    initial_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_code: Mapped[str] = mapped_column(String(40), default='')
    latest_run_id: Mapped[str | None] = mapped_column(String, nullable=True)


class FinancialSourceJob(Entity, Base):
    __tablename__ = 'finance_source_jobs'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'source_id', 'slot_key', name='uq_finance_source_job_slot'),
        Index('ix_finance_source_jobs_due', 'state', 'next_attempt_at'),
        Index('uq_finance_source_active_job', 'tenant_id', 'source_id', unique=True,
              sqlite_where=text("state IN ('queued','running','retry')"), postgresql_where=text("state IN ('queued','running','retry')")),
    )
    source_id: Mapped[str] = mapped_column(String)
    source_version: Mapped[int] = mapped_column(Integer)
    slot_key: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(20), default='queued')
    lease_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str] = mapped_column(String(40), default='')
    run_id: Mapped[str | None] = mapped_column(String, nullable=True)


class FinancialSourceRun(Entity, Base):
    __tablename__ = 'finance_source_runs'
    __table_args__ = (UniqueConstraint('tenant_id', 'job_id', name='uq_finance_source_run_job'),
                     Index('ix_finance_source_runs_source', 'tenant_id', 'source_id', 'created_at'))
    source_id: Mapped[str] = mapped_column(String)
    job_id: Mapped[str] = mapped_column(String)
    source_version: Mapped[int] = mapped_column(Integer)
    raw_hash: Mapped[str] = mapped_column(String(64))
    content_hash: Mapped[str] = mapped_column(String(64))
    preview_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[dict] = mapped_column(JSON)


class FinancialSourceApplication(Entity, Base):
    __tablename__ = 'finance_source_applications'
    __table_args__ = (UniqueConstraint('tenant_id', 'request_key', name='uq_finance_source_application_key'),)
    source_id: Mapped[str] = mapped_column(String)
    run_id: Mapped[str] = mapped_column(String)
    source_version: Mapped[int] = mapped_column(Integer)
    preview_hash: Mapped[str] = mapped_column(String(64))
    request_key: Mapped[str] = mapped_column(String(64))
    selected_rows: Mapped[list] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)


class FinancialSourceItem(Entity, Base):
    __tablename__ = 'finance_source_items'
    __table_args__ = (UniqueConstraint('tenant_id', 'source_id', 'identity_key', name='uq_finance_source_item_identity'),)
    source_id: Mapped[str] = mapped_column(String)
    identity_key: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str] = mapped_column(String(20))
    target_id: Mapped[str] = mapped_column(String)
    target_version: Mapped[int] = mapped_column(Integer)
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    last_source: Mapped[dict] = mapped_column(JSON)
    source_ref: Mapped[dict] = mapped_column(JSON)
    removed: Mapped[bool] = mapped_column(Boolean, default=False)


def immutable(*_):
    raise ValueError('Linked financial source evidence is append-only')


for model in (FinancialSourceRun, FinancialSourceApplication):
    event.listen(model, 'before_update', immutable)
    event.listen(model, 'before_delete', immutable)
    table = model.__tablename__
    for verb in ('UPDATE', 'DELETE'):
        event.listen(model.__table__, 'after_create', DDL(
            f"CREATE TRIGGER {table}_no_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT,'Linked financial source evidence is append-only'); END"
        ).execute_if(dialect='sqlite'))
    event.listen(model.__table__, 'after_create', DDL(
        "CREATE OR REPLACE FUNCTION reject_finance_source_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Linked financial source evidence is append-only'; END $$"
    ).execute_if(dialect='postgresql'))
    event.listen(model.__table__, 'after_create', DDL(
        f'CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_finance_source_mutation()'
    ).execute_if(dialect='postgresql'))
