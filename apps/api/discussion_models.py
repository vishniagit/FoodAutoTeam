"""Persistent discussion messages attached to existing task/approval visibility."""
from sqlalchemy import Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity

class DiscussionMessage(Entity, Base):
    __tablename__ = 'discussion_messages'
    __table_args__ = (
        Index('ix_discussion_thread', 'tenant_id', 'object_type', 'object_id', 'created_at', 'id'),
        UniqueConstraint('tenant_id', 'actor', 'request_id', name='uq_discussion_request'),
    )
    object_type: Mapped[str] = mapped_column(String(16))
    object_id: Mapped[str] = mapped_column(String)
    actor: Mapped[str] = mapped_column(String)
    actor_label: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(String(4000))
    request_id: Mapped[str] = mapped_column(String(36))


class DiscussionRead(Entity, Base):
    __tablename__ = 'discussion_reads'
    __table_args__ = (UniqueConstraint('tenant_id','object_type','object_id','actor', name='uq_discussion_personal_read'),)
    object_type: Mapped[str] = mapped_column(String(16))
    object_id: Mapped[str] = mapped_column(String)
    actor: Mapped[str] = mapped_column(String)
    last_message_id: Mapped[str] = mapped_column(String)
