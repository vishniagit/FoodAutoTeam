"""Versioned records for assortment committee admission, meetings and decisions."""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity


class CommitteePolicy(Entity, Base):
    __tablename__ = 'assortment_committee_policies'
    __table_args__ = (UniqueConstraint('tenant_id', 'version'),)
    version: Mapped[int] = mapped_column(Integer)
    settings: Mapped[dict] = mapped_column(JSON)
    author: Mapped[str] = mapped_column(String)


class CommitteeCase(Entity, Base):
    __tablename__ = 'idea_committee_cases'
    __table_args__ = (UniqueConstraint('tenant_id', 'idea_id'), Index('ix_committee_queue', 'tenant_id', 'state', 'admitted_at'))
    idea_id: Mapped[str] = mapped_column(ForeignKey('ideas.id'))
    idea_version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(24), default='draft')
    version: Mapped[int] = mapped_column(Integer, default=1)
    owner_id: Mapped[str] = mapped_column(String)
    triage_by: Mapped[str | None] = mapped_column(String)
    triage_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    admitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    research_ref: Mapped[str | None] = mapped_column(String)
    snapshot_id: Mapped[str | None] = mapped_column(String)
    reviews: Mapped[dict] = mapped_column(JSON, default=dict)
    filter_result: Mapped[str | None] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(2000), default='')


class CommitteeSnapshot(Entity, Base):
    __tablename__ = 'assortment_material_snapshots'
    case_id: Mapped[str] = mapped_column(ForeignKey('idea_committee_cases.id'), index=True)
    idea_version: Mapped[int] = mapped_column(Integer)
    research_ref: Mapped[str] = mapped_column(String)
    shortlist_ref: Mapped[str | None] = mapped_column(String)
    policy_version: Mapped[int | None] = mapped_column(Integer)
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    content_hash: Mapped[str] = mapped_column(String(64))
    content: Mapped[dict] = mapped_column(JSON)


class CommitteeMeeting(Entity, Base):
    __tablename__ = 'assortment_meetings'
    __table_args__ = (
        Index('ix_committee_meeting_start', 'tenant_id', 'starts_at'),
        Index('uq_committee_weekly_draft', 'tenant_id', unique=True,
              postgresql_where=text("state = 'draft' AND NOT extraordinary"),
              sqlite_where=text("state = 'draft' AND NOT extraordinary")),
    )
    state: Mapped[str] = mapped_column(String(20), default='draft')
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    timezone: Mapped[str] = mapped_column(String(64))
    extraordinary: Mapped[bool] = mapped_column(Boolean)
    chair_subject: Mapped[str | None] = mapped_column(String)
    secretary_subject: Mapped[str | None] = mapped_column(String)
    replacements: Mapped[list] = mapped_column(JSON, default=list)
    selected_case_ids: Mapped[list | None] = mapped_column(JSON)
    policy_version: Mapped[int | None] = mapped_column(Integer)
    policy_snapshot: Mapped[dict | None] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)


class CommitteeMember(Entity, Base):
    __tablename__ = 'assortment_meeting_members'
    __table_args__ = (UniqueConstraint('meeting_id', 'subject'), UniqueConstraint('meeting_id', 'seat_id'))
    meeting_id: Mapped[str] = mapped_column(ForeignKey('assortment_meetings.id'), index=True)
    seat_id: Mapped[str] = mapped_column(String)
    employee_id: Mapped[str] = mapped_column(String)
    subject: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String(200))
    roles: Mapped[list] = mapped_column(JSON)
    voting: Mapped[bool] = mapped_column(Boolean)
    chair: Mapped[bool] = mapped_column(Boolean)
    substitute: Mapped[bool] = mapped_column(Boolean)


class CommitteeItem(Entity, Base):
    __tablename__ = 'assortment_agenda_items'
    __table_args__ = (
        UniqueConstraint('meeting_id', 'position'),
        UniqueConstraint('case_id', 'round_no'),
        Index('uq_committee_active_case', 'tenant_id', 'case_id', unique=True,
              postgresql_where=text("state IN ('scheduled', 'open')"),
              sqlite_where=text("state IN ('scheduled', 'open')")),
    )
    meeting_id: Mapped[str] = mapped_column(ForeignKey('assortment_meetings.id'))
    case_id: Mapped[str] = mapped_column(ForeignKey('idea_committee_cases.id'))
    snapshot_id: Mapped[str] = mapped_column(ForeignKey('assortment_material_snapshots.id'))
    position: Mapped[int] = mapped_column(Integer)
    round_no: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20), default='scheduled')
    version: Mapped[int] = mapped_column(Integer, default=1)
    reason: Mapped[str] = mapped_column(String(2000), default='')


class CommitteeScore(Entity, Base):
    __tablename__ = 'assortment_scores'
    __table_args__ = (UniqueConstraint('item_id', 'criterion', 'revision'),)
    item_id: Mapped[str] = mapped_column(ForeignKey('assortment_agenda_items.id'))
    snapshot_id: Mapped[str] = mapped_column(ForeignKey('assortment_material_snapshots.id'))
    criterion: Mapped[str] = mapped_column(String(24))
    revision: Mapped[int] = mapped_column(Integer)
    author: Mapped[str] = mapped_column(String)
    evidence: Mapped[dict] = mapped_column(JSON)


class CommitteeVote(Entity, Base):
    __tablename__ = 'assortment_votes'
    __table_args__ = (UniqueConstraint('item_id', 'member_id', 'revision'),)
    item_id: Mapped[str] = mapped_column(ForeignKey('assortment_agenda_items.id'))
    member_id: Mapped[str] = mapped_column(ForeignKey('assortment_meeting_members.id'))
    revision: Mapped[int] = mapped_column(Integer)
    choice: Mapped[str] = mapped_column(String(20))
    comment: Mapped[str] = mapped_column(String(2000))
    special_opinion: Mapped[str] = mapped_column(String(2000))
    include_opinion: Mapped[bool] = mapped_column(Boolean)


class CommitteeDecision(Entity, Base):
    __tablename__ = 'assortment_decisions'
    __table_args__ = (UniqueConstraint('item_id'), Index('ix_committee_decision_case', 'case_id', 'idea_version_after'))
    item_id: Mapped[str] = mapped_column(ForeignKey('assortment_agenda_items.id'))
    case_id: Mapped[str] = mapped_column(ForeignKey('idea_committee_cases.id'))
    snapshot_id: Mapped[str] = mapped_column(ForeignKey('assortment_material_snapshots.id'))
    outcome: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(2000))
    author: Mapped[str] = mapped_column(String)
    idea_version_before: Mapped[int] = mapped_column(Integer)
    idea_version_after: Mapped[int] = mapped_column(Integer)
    approval_execution_id: Mapped[str | None] = mapped_column(String)
    supersedes_id: Mapped[str | None] = mapped_column(String)
    result: Mapped[dict] = mapped_column(JSON)


class CommitteeCondition(Entity, Base):
    __tablename__ = 'assortment_decision_conditions'
    decision_id: Mapped[str] = mapped_column(ForeignKey('assortment_decisions.id'), index=True)
    requirement: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default='open')
    version: Mapped[int] = mapped_column(Integer, default=1)
    evidence: Mapped[dict | None] = mapped_column(JSON)


class CommitteeProtocol(Entity, Base):
    __tablename__ = 'assortment_protocols'
    __table_args__ = (UniqueConstraint('meeting_id', 'revision'),)
    meeting_id: Mapped[str] = mapped_column(ForeignKey('assortment_meetings.id'))
    revision: Mapped[int] = mapped_column(Integer)
    previous_id: Mapped[str | None] = mapped_column(String)
    author: Mapped[str] = mapped_column(String)
    amendment: Mapped[str] = mapped_column(String(2000))
    content_hash: Mapped[str] = mapped_column(String(64))
    content: Mapped[dict] = mapped_column(JSON)


class CommitteeCommand(Entity, Base):
    __tablename__ = 'assortment_committee_commands'
    __table_args__ = (UniqueConstraint('tenant_id', 'request_key'),)
    request_key: Mapped[str] = mapped_column(String(120))
    fingerprint: Mapped[str] = mapped_column(String(64))
    target_id: Mapped[str] = mapped_column(String)


COMMITTEE_TABLES = (
    CommitteePolicy, CommitteeCase, CommitteeSnapshot, CommitteeMeeting, CommitteeMember,
    CommitteeItem, CommitteeScore, CommitteeVote, CommitteeDecision, CommitteeCondition,
    CommitteeProtocol, CommitteeCommand,
)
