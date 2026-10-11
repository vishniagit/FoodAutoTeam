"""Core-field provenance and immutable captured actual-value history."""
from datetime import datetime,date
from sqlalchemy import String,Integer,JSON,Date,DateTime,UniqueConstraint,Index,event
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base

CoreFieldBase=Base

class CoreFieldProvenance(CoreFieldBase):
    __tablename__='core_field_provenance'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','field_key',name='uq_core_field_binding'),)
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    sku_id:Mapped[str]=mapped_column(String)
    field_key:Mapped[str]=mapped_column(String(40))
    version:Mapped[int]=mapped_column(Integer)
    sku_version:Mapped[int]=mapped_column(Integer)
    field_value_hash:Mapped[str]=mapped_column(String(64))
    captured_value:Mapped[object|None]=mapped_column(JSON,nullable=True)
    owner_role:Mapped[str|None]=mapped_column(String(40),nullable=True)
    source_system:Mapped[str|None]=mapped_column(String(40),nullable=True)
    source_ref:Mapped[str|None]=mapped_column(String(200),nullable=True)
    effective_on:Mapped[date|None]=mapped_column(Date,nullable=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

class CoreFieldHistory(CoreFieldBase):
    __tablename__='core_field_history'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','field_key','version',name='uq_core_field_history_version'),
        UniqueConstraint('tenant_id','idempotency_key',name='uq_core_field_request'),
        Index('ix_core_field_history_page','tenant_id','sku_id','field_key','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    sku_id:Mapped[str]=mapped_column(String)
    field_key:Mapped[str]=mapped_column(String(40))
    version:Mapped[int]=mapped_column(Integer)
    sku_version:Mapped[int]=mapped_column(Integer)
    field_value_hash:Mapped[str]=mapped_column(String(64))
    owner_role:Mapped[str|None]=mapped_column(String(40),nullable=True)
    source_system:Mapped[str|None]=mapped_column(String(40),nullable=True)
    effective_on:Mapped[date|None]=mapped_column(Date,nullable=True)
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    previous_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    fingerprint:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

def immutable(*_):raise ValueError('Core-field provenance history is append-only')
event.listen(CoreFieldHistory,'before_update',immutable)
event.listen(CoreFieldHistory,'before_delete',immutable)
