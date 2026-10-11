"""Opt-in automatic capture policies and immutable configuration/observations."""
from datetime import datetime
from sqlalchemy import Boolean, DateTime, Integer, JSON, String, UniqueConstraint, Index, event, inspect
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base


CaptureBase = Base


class CapturePolicy(CaptureBase):
    __tablename__ = 'automatic_capture_policies'
    __table_args__ = (UniqueConstraint('tenant_id', 'kind', 'profile_role', name='uq_capture_profile'),
                      Index('ix_capture_scan', 'enabled', 'last_attempt_at', 'id'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String(30))
    profile_role: Mapped[str] = mapped_column(String(40))
    requires_finance: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    configuration: Mapped[dict] = mapped_column(JSON)
    configuration_hash: Mapped[str] = mapped_column(String(64))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CaptureConfiguration(CaptureBase):
    __tablename__ = 'automatic_capture_configurations'
    __table_args__ = (UniqueConstraint('tenant_id', 'idempotency_key', name='uq_capture_config_key'),
                      UniqueConstraint('tenant_id', 'policy_id', 'version', name='uq_capture_config_version'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String)
    policy_id: Mapped[str] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String)
    idempotency_key: Mapped[str] = mapped_column(String(36))
    request_hash: Mapped[str] = mapped_column(String(64))
    configuration_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CaptureEvidence(CaptureBase):
    __tablename__ = 'automatic_capture_evidence'
    __table_args__ = (UniqueConstraint('tenant_id', 'policy_id', 'business_period', name='uq_capture_period'),
                      Index('ix_capture_history', 'tenant_id', 'policy_id', 'created_at', 'id'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String)
    policy_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(30))
    profile_role: Mapped[str] = mapped_column(String(40))
    requires_finance: Mapped[bool] = mapped_column(Boolean)
    business_period: Mapped[str] = mapped_column(String(10))
    policy_version: Mapped[int] = mapped_column(Integer)
    source_hash: Mapped[str] = mapped_column(String(64))
    snapshot_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def immutable(*_):
    raise ValueError('Automatic capture evidence is append-only')


for model in (CaptureConfiguration, CaptureEvidence):
    event.listen(model, 'before_update', immutable)
    event.listen(model, 'before_delete', immutable)


def fixed_identity(_, __, row):
    if any(inspect(row).attrs[key].history.has_changes() for key in ('id', 'tenant_id', 'kind', 'profile_role', 'created_at')):
        raise ValueError('Capture policy scope must be preserved')


event.listen(CapturePolicy, 'before_update', fixed_identity)
event.listen(CapturePolicy, 'before_delete', immutable)
