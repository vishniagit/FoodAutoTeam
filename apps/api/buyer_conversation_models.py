"""Independent preparation metadata; not imported by the running application."""
from datetime import datetime
from sqlalchemy import String,Integer,Boolean,DateTime,JSON,UniqueConstraint,Index,event,inspect
from sqlalchemy.orm import DeclarativeBase,Mapped,mapped_column
from .models import now


from .models import Base
ConversationBase=Base


class BuyerThread(ConversationBase):
    __tablename__='buyer_threads'
    __table_args__=(UniqueConstraint('tenant_id','channel','kind','source_id',name='uq_buyer_thread_source'),UniqueConstraint('tenant_id','idempotency_key',name='uq_buyer_thread_key'),Index('ix_buyer_thread_page','tenant_id','created_at','id'))
    id:Mapped[str]=mapped_column(String(36),primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String)
    sku_id:Mapped[str]=mapped_column(String)
    channel:Mapped[str]=mapped_column(String(10))
    kind:Mapped[str]=mapped_column(String(12))
    source_id:Mapped[str]=mapped_column(String(120))
    source_ref:Mapped[str]=mapped_column(String(500))
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    received_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    status:Mapped[str]=mapped_column(String(30))
    version:Mapped[int]=mapped_column(Integer,default=1)
    safety_flag:Mapped[bool]=mapped_column(Boolean,default=False)
    draft:Mapped[str|None]=mapped_column(String(4000),nullable=True)
    sla:Mapped[dict|None]=mapped_column(JSON(none_as_null=True),nullable=True)
    due_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    first_reply_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    chain_hash:Mapped[str]=mapped_column(String(64))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)


class BuyerMessage(ConversationBase):
    __tablename__='buyer_messages'
    __table_args__=(UniqueConstraint('tenant_id','thread_id','direction','source_id',name='uq_buyer_message_source'),Index('ix_buyer_message_page','tenant_id','thread_id','created_at','id'))
    id:Mapped[str]=mapped_column(String(36),primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String)
    thread_id:Mapped[str]=mapped_column(String(36))
    direction:Mapped[str]=mapped_column(String(12))
    source_id:Mapped[str]=mapped_column(String(120))
    source_ref:Mapped[str]=mapped_column(String(500))
    text:Mapped[str]=mapped_column(String(4000))
    occurred_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)


class BuyerThreadEvent(ConversationBase):
    __tablename__='buyer_thread_events'
    __table_args__=(UniqueConstraint('tenant_id','thread_id','version',name='uq_buyer_event_version'),UniqueConstraint('tenant_id','idempotency_key',name='uq_buyer_event_key'),Index('ix_buyer_event_page','tenant_id','thread_id','created_at','id'))
    id:Mapped[str]=mapped_column(String(36),primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String)
    thread_id:Mapped[str]=mapped_column(String(36))
    version:Mapped[int]=mapped_column(Integer)
    action:Mapped[str]=mapped_column(String(40))
    actor:Mapped[str]=mapped_column(String)
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    previous_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    fingerprint:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)


def immutable(*_):raise ValueError('Buyer conversation evidence is append-only')


def fixed_source(_,__,row):
    state=inspect(row)
    if any(state.attrs[key].history.has_changes() for key in ('id','tenant_id','sku_id','channel','kind','source_id','source_ref','idempotency_key','request_hash','received_at','sla','due_at','created_at')):raise ValueError('Buyer thread source and declared SLA are immutable')


for model in (BuyerMessage,BuyerThreadEvent):
    event.listen(model,'before_update',immutable)
    event.listen(model,'before_delete',immutable)
event.listen(BuyerThread,'before_update',fixed_source)
event.listen(BuyerThread,'before_delete',immutable)
