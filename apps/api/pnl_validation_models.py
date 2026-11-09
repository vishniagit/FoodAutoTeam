"""Immutable validation and normalization evidence, separate from report values."""
from datetime import date
from sqlalchemy import Date, DDL, JSON, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class PnlValidationRun(Entity, Base):
    __tablename__ = 'pnl_validation_runs'
    __table_args__ = (UniqueConstraint('tenant_id', 'month', 'fingerprint', name='uq_pnl_validation_basis'),)
    month: Mapped[date] = mapped_column(Date)
    fingerprint: Mapped[str] = mapped_column(String(64))
    algorithm: Mapped[str] = mapped_column(String(80))
    state: Mapped[str] = mapped_column(String(30))
    checks: Mapped[dict] = mapped_column(JSON)
    event_id: Mapped[str] = mapped_column(String)


class MarketplaceNormalizationRun(Entity, Base):
    __tablename__ = 'marketplace_normalization_runs'
    __table_args__ = (UniqueConstraint('tenant_id', 'preview_hash', name='uq_marketplace_normalization_preview'),)
    preview_hash: Mapped[str] = mapped_column(String(64))
    normalizer: Mapped[str] = mapped_column(String(80))
    actor: Mapped[str] = mapped_column(String(200))
    changes: Mapped[list] = mapped_column(JSON)
    summary: Mapped[dict] = mapped_column(JSON)


def immutable(*_):
    raise ValueError('Financial verification evidence is append-only')


for model in (PnlValidationRun, MarketplaceNormalizationRun):
    event.listen(model, 'before_update', immutable)
    event.listen(model, 'before_delete', immutable)
    table = model.__tablename__
    for verb in ('UPDATE', 'DELETE'):
        event.listen(model.__table__, 'after_create', DDL(
            f"CREATE TRIGGER {table}_no_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT,'Financial verification evidence is append-only'); END"
        ).execute_if(dialect='sqlite'))
    event.listen(model.__table__, 'after_create', DDL(
        "CREATE OR REPLACE FUNCTION reject_finance_verification_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Financial verification evidence is append-only'; END $$"
    ).execute_if(dialect='postgresql'))
    event.listen(model.__table__, 'after_create', DDL(
        f'CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_finance_verification_mutation()'
    ).execute_if(dialect='postgresql'))
