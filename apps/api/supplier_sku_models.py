"""Independent preparation for explicit operational supplier/SKU conditions."""
from datetime import date,datetime
from decimal import Decimal
from sqlalchemy import String,Integer,Date,DateTime,JSON,UniqueConstraint,Index,Numeric,event,text
from sqlalchemy.orm import DeclarativeBase,Mapped,mapped_column

from .models import Base,Entity
ConditionBase=Base

class SupplierSKUCondition(ConditionBase):
    __tablename__='supplier_sku_conditions'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','supplier_id',name='uq_supplier_sku_pair'),
        Index('ix_supplier_sku_conditions_page','tenant_id','created_at','id'),
        Index('uq_active_primary_supplier_sku','tenant_id','sku_id',unique=True,sqlite_where=text("assignment='primary' AND state='active'"),postgresql_where=text("assignment='primary' AND state='active'")))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    sku_id:Mapped[str]=mapped_column(String)
    supplier_id:Mapped[str]=mapped_column(String)
    version:Mapped[int]=mapped_column(Integer)
    sku_version:Mapped[int]=mapped_column(Integer)
    supplier_version:Mapped[int]=mapped_column(Integer)
    assignment:Mapped[str]=mapped_column(String(20))
    state:Mapped[str]=mapped_column(String(20))
    lead_days:Mapped[int|None]=mapped_column(Integer,nullable=True)
    moq:Mapped[int|None]=mapped_column(Integer,nullable=True)
    pack_units:Mapped[int|None]=mapped_column(Integer,nullable=True)
    conditions:Mapped[str]=mapped_column(String(2000))
    source_ref:Mapped[str]=mapped_column(String(200))
    effective_on:Mapped[date]=mapped_column(Date)
    reference_kind:Mapped[str|None]=mapped_column(String(20),nullable=True)
    reference_id:Mapped[str|None]=mapped_column(String,nullable=True)
    reference_version:Mapped[int|None]=mapped_column(Integer,nullable=True)
    reference_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    head_hash:Mapped[str]=mapped_column(String(64))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

class SupplierSKUConditionHistory(ConditionBase):
    __tablename__='supplier_sku_condition_history'
    __table_args__=(UniqueConstraint('tenant_id','binding_id','version',name='uq_supplier_sku_history_version'),UniqueConstraint('tenant_id','idempotency_key',name='uq_supplier_sku_history_request'),Index('ix_supplier_sku_history_page','tenant_id','binding_id','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    binding_id:Mapped[str]=mapped_column(String)
    sku_id:Mapped[str]=mapped_column(String)
    supplier_id:Mapped[str]=mapped_column(String)
    version:Mapped[int]=mapped_column(Integer)
    action:Mapped[str]=mapped_column(String(30))
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    previous_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    fingerprint:Mapped[str]=mapped_column(String(64))
    actor_hash:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

def immutable(*_):raise ValueError('Supplier/SKU condition history is append-only')
event.listen(SupplierSKUConditionHistory,'before_update',immutable)
event.listen(SupplierSKUConditionHistory,'before_delete',immutable)


class SKUProcurementParameter(Entity,Base):
    __tablename__='sku_procurement_parameters'
    __table_args__=(UniqueConstraint('tenant_id','sku_id'),)
    sku_id:Mapped[str]=mapped_column(String)
    version:Mapped[int]=mapped_column(Integer,default=1)
    supplier_id:Mapped[str|None]=mapped_column(String,nullable=True)
    unit_price:Mapped[Decimal|None]=mapped_column(Numeric(18,6),nullable=True)
    production_days:Mapped[int|None]=mapped_column(Integer,nullable=True)
    delivery_days:Mapped[int|None]=mapped_column(Integer,nullable=True)
    moq:Mapped[int|None]=mapped_column(Integer,nullable=True)
    pack_units:Mapped[int|None]=mapped_column(Integer,nullable=True)
    shelf_life_days:Mapped[int|None]=mapped_column(Integer,nullable=True)
    safety_days:Mapped[int|None]=mapped_column(Integer,nullable=True)
    source_ref:Mapped[str]=mapped_column(String(1000))
    effective_on:Mapped[date]=mapped_column(Date)


class SKUProcurementParameterHistory(Entity,Base):
    __tablename__='sku_procurement_parameter_history'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','version'),)
    sku_id:Mapped[str]=mapped_column(String)
    version:Mapped[int]=mapped_column(Integer)
    snapshot:Mapped[dict]=mapped_column(JSON)
    created_by:Mapped[str]=mapped_column(String(200))


event.listen(SKUProcurementParameterHistory,'before_update',immutable)
event.listen(SKUProcurementParameterHistory,'before_delete',immutable)
