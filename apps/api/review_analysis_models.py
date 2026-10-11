from sqlalchemy import Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class ReviewLexicon(Entity, Base):
    __tablename__ = 'review_lexicons'
    __table_args__ = (UniqueConstraint('tenant_id'),)
    topics: Mapped[list] = mapped_column(JSON)
    source: Mapped[str] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(Integer, default=1)


class ReviewAnalysis(Entity, Base):
    __tablename__ = 'review_analyses'
    __table_args__ = (UniqueConstraint('tenant_id', 'fingerprint'),)
    fingerprint: Mapped[str] = mapped_column(String(64))
    input_snapshot: Mapped[dict] = mapped_column(JSON)
    result_snapshot: Mapped[dict] = mapped_column(JSON)
    algorithm_version: Mapped[str] = mapped_column(String(40), default='lexical-topics-v1')


class ReviewIdeaLink(Entity, Base):
    __tablename__ = 'review_idea_links'
    __table_args__ = (UniqueConstraint('tenant_id', 'analysis_id', 'cluster_id'),)
    analysis_id: Mapped[str] = mapped_column(String)
    cluster_id: Mapped[str] = mapped_column(String(64))
    idea_id: Mapped[str] = mapped_column(String)
    request_fingerprint: Mapped[str] = mapped_column(String(64))
