"""Versioned operational annotations, shared application metadata."""
from datetime import datetime,date
from sqlalchemy import String,Integer,Date,DateTime,JSON,UniqueConstraint,Index,event
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base

AttributeBase=Base

class SKUAttribute(AttributeBase):
    __tablename__='sku_attributes'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','key',name='uq_sku_attribute_key'),)
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    sku_id:Mapped[str]=mapped_column(String)
    key:Mapped[str]=mapped_column(String(80))
    version:Mapped[int]=mapped_column(Integer)
    sku_version:Mapped[int]=mapped_column(Integer)
    value:Mapped[object]=mapped_column(JSON)
    owner_role:Mapped[str]=mapped_column(String(40))
    source_kind:Mapped[str]=mapped_column(String(40))
    source_ref:Mapped[str]=mapped_column(String(200))
    effective_on:Mapped[date]=mapped_column(Date)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

class SKUAttributeHistory(AttributeBase):
    __tablename__='sku_attribute_history'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','key','version',name='uq_sku_attribute_history_version'),
        UniqueConstraint('tenant_id','idempotency_key',name='uq_sku_attribute_request'),
        Index('ix_sku_attribute_history_page','tenant_id','sku_id','key','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    sku_id:Mapped[str]=mapped_column(String)
    key:Mapped[str]=mapped_column(String(80))
    version:Mapped[int]=mapped_column(Integer)
    sku_version:Mapped[int]=mapped_column(Integer)
    owner_role:Mapped[str]=mapped_column(String(40))
    source_kind:Mapped[str]=mapped_column(String(40))
    effective_on:Mapped[date]=mapped_column(Date)
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    previous_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    fingerprint:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

def immutable(*_):raise ValueError('Attribute history is append-only')
event.listen(SKUAttributeHistory,'before_update',immutable)
event.listen(SKUAttributeHistory,'before_delete',immutable)
