from datetime import datetime
from sqlalchemy import DateTime,Integer,JSON,String,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,Entity


class RFQRequest(Entity,Base):
    __tablename__='rfq_requests'
    __table_args__=(UniqueConstraint('tenant_id','idempotency_key'),)
    supplier_id:Mapped[str]=mapped_column(String,index=True)
    sku_id:Mapped[str]=mapped_column(String,index=True)
    quantity:Mapped[int]=mapped_column(Integer)
    deadline_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    conditions:Mapped[str]=mapped_column(String(12000))
    conditions_source:Mapped[str]=mapped_column(String(2000))
    source_snapshot:Mapped[dict]=mapped_column(JSON)
    text:Mapped[str]=mapped_column(String(24000))
    status:Mapped[str]=mapped_column(String,default='draft',index=True)
    cycle:Mapped[int]=mapped_column(Integer,default=0)
    version:Mapped[int]=mapped_column(Integer,default=1)
    creator:Mapped[str]=mapped_column(String)
    idempotency_key:Mapped[str]=mapped_column(String(100))
    fingerprint:Mapped[str]=mapped_column(String(64))


class RFQEvent(Entity,Base):
    __tablename__='rfq_events'
    __table_args__=(UniqueConstraint('tenant_id','request_id','idempotency_key'),)
    request_id:Mapped[str]=mapped_column(String,index=True)
    kind:Mapped[str]=mapped_column(String)
    occurred_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    actor:Mapped[str]=mapped_column(String)
    source:Mapped[str]=mapped_column(String(2000))
    note:Mapped[str]=mapped_column(String(12000))
    quote_id:Mapped[str|None]=mapped_column(String,nullable=True)
    data:Mapped[dict]=mapped_column(JSON,default=dict)
    idempotency_key:Mapped[str]=mapped_column(String(100))
    fingerprint:Mapped[str]=mapped_column(String(64))
