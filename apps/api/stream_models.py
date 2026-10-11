from datetime import date
from sqlalchemy import Boolean, Date, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class StreamDefinition(Entity,Base):
    __tablename__='stream_definitions'
    __table_args__=(UniqueConstraint('tenant_id','template_key','account_scope'),)
    template_key:Mapped[str]=mapped_column(String(80))
    account_scope:Mapped[str]=mapped_column(String)
    name:Mapped[str]=mapped_column(String(200))
    import_stream:Mapped[str|None]=mapped_column(String(200),nullable=True)
    active:Mapped[bool]=mapped_column(Boolean,default=True)
    interval_minutes:Mapped[int]=mapped_column(Integer,default=1440)
    version:Mapped[int]=mapped_column(Integer,default=1)
    checkpoint_version:Mapped[int]=mapped_column(Integer,default=0)
    checkpoint:Mapped[dict]=mapped_column(JSON,default=dict)


class StreamCheckpoint(Entity,Base):
    __tablename__='stream_checkpoints'
    __table_args__=(UniqueConstraint('tenant_id','stream_id','version'),)
    stream_id:Mapped[str]=mapped_column(String,index=True)
    version:Mapped[int]=mapped_column(Integer)
    actor:Mapped[str]=mapped_column(String)
    position:Mapped[dict]=mapped_column(JSON)


class StreamReprocessRequest(Entity,Base):
    __tablename__='stream_reprocess_requests'
    __table_args__=(UniqueConstraint('tenant_id','idempotency_key'),)
    stream_id:Mapped[str]=mapped_column(String,index=True)
    idempotency_key:Mapped[str]=mapped_column(String(100))
    request_hash:Mapped[str]=mapped_column(String(64))
    start:Mapped[date|None]=mapped_column(Date,nullable=True)
    end:Mapped[date|None]=mapped_column(Date,nullable=True)
    reason:Mapped[str]=mapped_column(String(2000))
    requester:Mapped[str]=mapped_column(String)
    stream_snapshot:Mapped[dict]=mapped_column(JSON)
    batch_baseline:Mapped[dict]=mapped_column(JSON)
    status:Mapped[str]=mapped_column(String(30),default='pending')
    version:Mapped[int]=mapped_column(Integer,default=1)
    evidence:Mapped[dict]=mapped_column(JSON,default=dict)
