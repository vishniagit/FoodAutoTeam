"""Independent internal manual shipment register; not physical stock movement."""
from datetime import date,datetime
from sqlalchemy import String,Integer,Boolean,Date,DateTime,JSON,UniqueConstraint,Index,CheckConstraint,event
from sqlalchemy.orm import DeclarativeBase,Mapped,mapped_column
from .models import Base
ShipmentBase=Base
class ShipmentPlan(ShipmentBase):
    __tablename__='shipment_plans'
    __table_args__=(Index('ix_shipment_plans_page','tenant_id','created_at','id'),CheckConstraint('accepted_units>=0 AND sent_units>=accepted_units AND planned_units>=sent_units AND planned_units>0',name='ck_shipment_counts'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    sku_id:Mapped[str]=mapped_column(String)
    sku_version:Mapped[int]=mapped_column(Integer)
    version:Mapped[int]=mapped_column(Integer)
    channel:Mapped[str]=mapped_column(String(10))
    account_label:Mapped[str]=mapped_column(String(120))
    origin_label:Mapped[str]=mapped_column(String(200))
    destination_label:Mapped[str]=mapped_column(String(200))
    declared_slot:Mapped[str|None]=mapped_column(String(200),nullable=True)
    planned_on:Mapped[date]=mapped_column(Date)
    planned_units:Mapped[int]=mapped_column(Integer)
    sent_units:Mapped[int]=mapped_column(Integer)
    accepted_units:Mapped[int]=mapped_column(Integer)
    accepted_final:Mapped[bool]=mapped_column(Boolean)
    cancelled:Mapped[bool]=mapped_column(Boolean)
    source_ref:Mapped[str]=mapped_column(String(200))
    source_note:Mapped[str]=mapped_column(String(2000))
    task_id:Mapped[str|None]=mapped_column(String,nullable=True)
    head_hash:Mapped[str]=mapped_column(String(64))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
class ShipmentEvidence(ShipmentBase):
    __tablename__='shipment_evidence'
    __table_args__=(UniqueConstraint('tenant_id','idempotency_key',name='uq_shipment_request'),UniqueConstraint('tenant_id','plan_id','version',name='uq_shipment_version'),Index('ix_shipment_evidence_page','tenant_id','plan_id','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    plan_id:Mapped[str]=mapped_column(String)
    version:Mapped[int]=mapped_column(Integer)
    action:Mapped[str]=mapped_column(String(30))
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    previous_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    fingerprint:Mapped[str]=mapped_column(String(64))
    actor_hash:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
def immutable(*args):raise ValueError('Shipment evidence is append-only')
event.listen(ShipmentEvidence,'before_update',immutable)
event.listen(ShipmentEvidence,'before_delete',immutable)
