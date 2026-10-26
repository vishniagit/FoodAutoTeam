from sqlalchemy import Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class AssistantConversation(Entity, Base):
    __tablename__='assistant_conversations'
    __table_args__=(Index('ix_assistant_conversations_owner','tenant_id','owner_id','updated_at'),)
    owner_id:Mapped[str]=mapped_column(String(200))
    title:Mapped[str]=mapped_column(String(200))


class AssistantMessage(Entity, Base):
    __tablename__='assistant_messages'
    __table_args__=(Index('ix_assistant_messages_conversation','tenant_id','conversation_id','created_at'),)
    conversation_id:Mapped[str]=mapped_column(String)
    role:Mapped[str]=mapped_column(String(20))
    text:Mapped[str]=mapped_column(Text)
    page:Mapped[str|None]=mapped_column(String(200),nullable=True)
    sources:Mapped[list]=mapped_column(JSON,default=list)
    call_id:Mapped[str|None]=mapped_column(String,nullable=True)
    rating:Mapped[int|None]=mapped_column(Integer,nullable=True)
