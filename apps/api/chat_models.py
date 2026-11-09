"""Tenant-scoped work groups and immutable message/task evidence."""
from sqlalchemy import Boolean, Index, Integer, JSON, LargeBinary, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class GroupChat(Entity, Base):
    __tablename__ = 'group_chats'
    __table_args__ = (UniqueConstraint('tenant_id', 'creator', 'request_key'),)
    title: Mapped[str] = mapped_column(String(160))
    owner_id: Mapped[str] = mapped_column(String)
    creator: Mapped[str] = mapped_column(String(200))
    request_key: Mapped[str] = mapped_column(String(36))
    request_hash: Mapped[str] = mapped_column(String(64))
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    seq: Mapped[int] = mapped_column(Integer, default=0)


class ChatMember(Entity, Base):
    __tablename__ = 'group_chat_members'
    __table_args__ = (UniqueConstraint('tenant_id', 'chat_id', 'employee_id'), Index('ix_chat_member_employee', 'tenant_id', 'employee_id', 'active', 'chat_id'))
    chat_id: Mapped[str] = mapped_column(String)
    employee_id: Mapped[str] = mapped_column(String)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ChatRead(Entity, Base):
    __tablename__ = 'group_chat_reads'
    __table_args__ = (UniqueConstraint('tenant_id', 'chat_id', 'actor'),)
    chat_id: Mapped[str] = mapped_column(String)
    actor: Mapped[str] = mapped_column(String(200))
    last_read_seq: Mapped[int] = mapped_column(Integer, default=0)
    muted: Mapped[bool] = mapped_column(Boolean, default=False)


class ChatMessage(Entity, Base):
    __tablename__ = 'group_chat_messages'
    __table_args__ = (UniqueConstraint('tenant_id', 'chat_id', 'seq'), UniqueConstraint('tenant_id', 'actor', 'request_key'),
                     Index('ix_chat_message_thread', 'tenant_id', 'chat_id', 'seq'))
    chat_id: Mapped[str] = mapped_column(String)
    actor: Mapped[str] = mapped_column(String(200))
    author_id: Mapped[str] = mapped_column(String)
    author_label: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(String(4000))
    reply_to_id: Mapped[str | None] = mapped_column(String, nullable=True)
    seq: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    request_key: Mapped[str] = mapped_column(String(36))
    request_hash: Mapped[str] = mapped_column(String(64))


class ChatRevision(Entity, Base):
    __tablename__ = 'group_chat_revisions'
    __table_args__ = (UniqueConstraint('tenant_id', 'message_id', 'version'),)
    message_id: Mapped[str] = mapped_column(String)
    version: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String(200))
    snapshot: Mapped[dict] = mapped_column(JSON)


class ChatEvent(Entity, Base):
    __tablename__ = 'group_chat_events'
    __table_args__ = (UniqueConstraint('tenant_id', 'chat_id', 'seq'), Index('ix_chat_event_cursor', 'tenant_id', 'chat_id', 'seq'))
    chat_id: Mapped[str] = mapped_column(String)
    seq: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(30))
    object_id: Mapped[str | None] = mapped_column(String, nullable=True)


class ChatFile(Entity, Base):
    __tablename__ = 'group_chat_files'
    __table_args__ = (UniqueConstraint('tenant_id', 'actor', 'request_key'),)
    chat_id: Mapped[str] = mapped_column(String)
    actor: Mapped[str] = mapped_column(String(200))
    file_name: Mapped[str] = mapped_column(String(200))
    mime_type: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    request_key: Mapped[str] = mapped_column(String(36))
    request_hash: Mapped[str] = mapped_column(String(64))


class ChatMessageFile(Entity, Base):
    __tablename__ = 'group_chat_message_files'
    __table_args__ = (UniqueConstraint('tenant_id', 'file_id'), Index('ix_chat_message_file', 'tenant_id', 'message_id'))
    message_id: Mapped[str] = mapped_column(String)
    file_id: Mapped[str] = mapped_column(String)
    position: Mapped[int] = mapped_column(Integer)


class ChatTaskOrigin(Entity, Base):
    __tablename__ = 'group_chat_task_origins'
    __table_args__ = (UniqueConstraint('tenant_id', 'task_id'), UniqueConstraint('tenant_id', 'actor', 'request_key'),
                     Index('ix_chat_task_message', 'tenant_id', 'chat_id', 'message_id'))
    chat_id: Mapped[str] = mapped_column(String)
    message_id: Mapped[str] = mapped_column(String)
    task_id: Mapped[str] = mapped_column(String)
    actor: Mapped[str] = mapped_column(String(200))
    request_key: Mapped[str] = mapped_column(String(36))
    request_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)


IMMUTABLE = (ChatRevision, ChatEvent, ChatFile, ChatMessageFile, ChatTaskOrigin)


def immutable_chat(*_):
    raise ValueError('Chat evidence is append-only')


for model in IMMUTABLE:
    event.listen(model, 'before_update', immutable_chat)
    event.listen(model, 'before_delete', immutable_chat)
