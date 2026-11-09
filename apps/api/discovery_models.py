"""Tenant-owned research, evidence and development dossiers."""
from datetime import datetime
from decimal import Decimal
from sqlalchemy import Boolean, DateTime, Integer, JSON, Numeric, String, UniqueConstraint, Index, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class DiscoveryPolicy(Entity, Base):
    __tablename__ = 'discovery_policies'
    __table_args__ = (UniqueConstraint('tenant_id'),)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    monthly_runs: Mapped[int] = mapped_column(Integer, default=100)
    monthly_budget: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal('1000'))
    run_reserve: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal('10'))
    version: Mapped[int] = mapped_column(Integer, default=1)


class DiscoverySearch(Entity, Base):
    __tablename__ = 'discovery_searches'
    __table_args__ = (UniqueConstraint('tenant_id', 'request_key'), Index('ix_discovery_queue', 'status', 'created_at'))
    creator: Mapped[str] = mapped_column(String(200))
    actor_roles: Mapped[list] = mapped_column(JSON, default=list)
    request_key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    brief: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default='queued')
    progress: Mapped[str] = mapped_column(String(300), default='Ожидает поиска')
    sources: Mapped[list] = mapped_column(JSON, default=list)
    error_code: Mapped[str] = mapped_column(String(60), default='')
    lease: Mapped[str | None] = mapped_column(String(36), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reserved_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal('0'))
    estimated_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class DiscoveryCandidate(Entity, Base):
    __tablename__ = 'discovery_candidates'
    __table_args__ = (UniqueConstraint('tenant_id', 'search_id', 'identity_key'),)
    search_id: Mapped[str] = mapped_column(String(36), index=True)
    identity_key: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    source_url: Mapped[str] = mapped_column(String(2000))
    summary: Mapped[str] = mapped_column(String(2000), default='')
    facts: Mapped[list] = mapped_column(JSON, default=list)
    unknowns: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(String(4000), default='')
    status: Mapped[str] = mapped_column(String(20), default='new')
    supplier_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class DiscoveryAssessment(Entity, Base):
    """Append-only candidate economics, including the evidence used at the time."""
    __tablename__ = 'discovery_assessments'
    __table_args__ = (UniqueConstraint('tenant_id', 'candidate_id', 'revision'),
                     UniqueConstraint('tenant_id', 'request_key'),
                     Index('ix_discovery_assessment_candidate', 'tenant_id', 'candidate_id', 'revision'))
    candidate_id: Mapped[str] = mapped_column(String(36))
    revision: Mapped[int] = mapped_column(Integer)
    request_key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    source_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(String(200))


class DiscoveryIdeaLink(Entity, Base):
    __tablename__ = 'discovery_idea_links'
    __table_args__ = (UniqueConstraint('tenant_id', 'candidate_id'),)
    candidate_id: Mapped[str] = mapped_column(String(36))
    idea_id: Mapped[str] = mapped_column(String(36))
    assessment_id: Mapped[str] = mapped_column(String(36))
    snapshot: Mapped[dict] = mapped_column(JSON)


def immutable_discovery_evidence(*_):
    raise ValueError('Discovery evidence is append-only')


for _model in (DiscoveryAssessment, DiscoveryIdeaLink):
    event.listen(_model, 'before_update', immutable_discovery_evidence)
    event.listen(_model, 'before_delete', immutable_discovery_evidence)


class SavedDiscovery(Entity, Base):
    __tablename__ = 'saved_discoveries'
    __table_args__ = (UniqueConstraint('tenant_id', 'request_key'),)
    creator: Mapped[str] = mapped_column(String(200))
    creator_roles: Mapped[list] = mapped_column(JSON, default=list)
    title: Mapped[str] = mapped_column(String(200))
    brief: Mapped[dict] = mapped_column(JSON)
    request_key: Mapped[str] = mapped_column(String(100))
    weekly: Mapped[bool] = mapped_column(Boolean, default=False)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_search_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    last_error: Mapped[str] = mapped_column(String(300), default='')
    version: Mapped[int] = mapped_column(Integer, default=1)


class ManufacturerProfile(Entity, Base):
    __tablename__ = 'manufacturer_profiles'
    __table_args__ = (UniqueConstraint('tenant_id', 'supplier_id'), UniqueConstraint('tenant_id', 'legal_key'))
    supplier_id: Mapped[str] = mapped_column(String(36))
    legal_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    history: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)


class DevelopmentDossier(Entity, Base):
    __tablename__ = 'development_dossiers'
    __table_args__ = (UniqueConstraint('tenant_id', 'request_key'),)
    title: Mapped[str] = mapped_column(String(200))
    creator: Mapped[str] = mapped_column(String(200))
    owner: Mapped[str] = mapped_column(String(200))
    request_key: Mapped[str] = mapped_column(String(100))
    candidate_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    supplier_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    sku_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    order_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    stage: Mapped[str] = mapped_column(String(30), default='brief')
    specification: Mapped[str] = mapped_column(String(8000), default='')
    revision: Mapped[int] = mapped_column(Integer, default=1)
    decisions: Mapped[dict] = mapped_column(JSON, default=dict)
    economics: Mapped[list] = mapped_column(JSON, default=list)
    due_on: Mapped[str | None] = mapped_column(String(10), nullable=True)
    budget: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    history: Mapped[list] = mapped_column(JSON, default=list)
    launched_on: Mapped[str | None] = mapped_column(String(10), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
