"""Versioned supplier search inputs, evidence and published snapshots."""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, JSON, String, Text, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity

# PP1 owns the lifecycle of these DiscoverySearch rows.
DISCOVERY_STATUS = 'supplier_research'


class SupplierResearchBrief(Entity, Base):
    __tablename__ = 'supplier_research_briefs'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'idea_id', 'revision', name='uq_supplier_brief_revision'),
        UniqueConstraint('tenant_id', 'request_key', name='uq_supplier_brief_request'),
    )

    idea_id: Mapped[str] = mapped_column(ForeignKey('ideas.id'))
    idea_version: Mapped[int]
    revision: Mapped[int]
    market_research_ref: Mapped[str | None] = mapped_column(ForeignKey('idea_research_runs.id'))
    created_by: Mapped[str] = mapped_column(String(200))
    confirmed_by: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default='draft')
    public_search_brief: Mapped[dict] = mapped_column(JSON)
    internal_rfq_brief: Mapped[dict] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(String(64))
    request_key: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str] = mapped_column(String(64))


class SupplierResearchRun(Entity, Base):
    __tablename__ = 'supplier_research_runs'
    __table_args__ = (
        UniqueConstraint('job_id', name='uq_supplier_run_job'),
        UniqueConstraint('search_id', name='uq_supplier_run_discovery'),
        UniqueConstraint('tenant_id', 'request_key', name='uq_supplier_run_request'),
        Index('ix_supplier_run_brief', 'brief_id', 'created_at'),
        Index('ix_supplier_run_quota', 'tenant_id', 'created_at'),
    )

    brief_id: Mapped[str] = mapped_column(ForeignKey('supplier_research_briefs.id'))
    search_id: Mapped[str] = mapped_column(ForeignKey('discovery_searches.id'))
    job_id: Mapped[str] = mapped_column(ForeignKey('ai_jobs.id'))
    request_key: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str] = mapped_column(String(64))
    schema_version: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(20), default='queued')
    phase: Mapped[str | None] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(default=1)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[list] = mapped_column(JSON, default=list)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    limits: Mapped[dict] = mapped_column(JSON)
    leads: Mapped[list] = mapped_column(JSON, default=list)
    refresh_reason: Mapped[str | None] = mapped_column(String(500))


class SupplierResearchSource(Entity, Base):
    __tablename__ = 'supplier_research_sources'
    __table_args__ = (UniqueConstraint('run_id', 'requested_url', name='uq_supplier_source_url'),)

    run_id: Mapped[str] = mapped_column(ForeignKey('supplier_research_runs.id'))
    requested_url: Mapped[str] = mapped_column(String(1000))
    url: Mapped[str | None] = mapped_column(String(1000))
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(20))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str | None] = mapped_column(String(64))
    fragments: Mapped[list] = mapped_column(JSON, default=list)


class SupplierCandidateEvidence(Entity, Base):
    __tablename__ = 'supplier_candidate_evidence'
    __table_args__ = (Index('ix_supplier_evidence_candidate', 'candidate_id'),)

    candidate_id: Mapped[str] = mapped_column(ForeignKey('discovery_candidates.id'))
    source_id: Mapped[str | None] = mapped_column(ForeignKey('supplier_research_sources.id'))
    field: Mapped[str] = mapped_column(String(30))
    value: Mapped[str | None] = mapped_column(String(500))
    excerpt: Mapped[str | None] = mapped_column(String(600))
    status: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[str | None] = mapped_column(String(10))
    what_to_check: Mapped[str] = mapped_column(String(350))


class SupplierResearchShortlist(Entity, Base):
    __tablename__ = 'supplier_research_shortlists'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'idea_id', 'revision', name='uq_supplier_shortlist_revision'),
        UniqueConstraint('tenant_id', 'request_key', name='uq_supplier_shortlist_request'),
    )

    idea_id: Mapped[str] = mapped_column(ForeignKey('ideas.id'))
    idea_version: Mapped[int]
    brief_id: Mapped[str] = mapped_column(ForeignKey('supplier_research_briefs.id'))
    brief_version: Mapped[int]
    run_id: Mapped[str] = mapped_column(ForeignKey('supplier_research_runs.id'))
    revision: Mapped[int]
    created_by: Mapped[str] = mapped_column(String(200))
    request_key: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str] = mapped_column(String(64))
    entries: Mapped[list] = mapped_column(JSON)


def immutable(*_):
    raise ValueError('Supplier research evidence and published shortlists are append-only')


for model in (SupplierResearchSource, SupplierCandidateEvidence, SupplierResearchShortlist):
    event.listen(model, 'before_update', immutable)
    event.listen(model, 'before_delete', immutable)
