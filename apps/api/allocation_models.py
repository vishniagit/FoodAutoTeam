"""Immutable manual multi-lot expense allocation; never a ledger posting."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Date, DateTime, event, Index, Integer, JSON, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, now


class LotChargeAllocation(Base):
    __tablename__='lot_charge_allocations'
    __table_args__=(UniqueConstraint('tenant_id','idempotency_key',name='uq_lot_allocation_key'),
        Index('ix_lot_allocations_tenant_created_id','tenant_id','created_at','id'))
    id: Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id: Mapped[str]=mapped_column(String,index=True)
    actor: Mapped[str]=mapped_column(String(200))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    effective_on: Mapped[date]=mapped_column(Date)
    currency: Mapped[str]=mapped_column(String(3))
    base_cost_source: Mapped[str]=mapped_column(String(500))
    note: Mapped[str]=mapped_column(String(2000))
    bases: Mapped[list]=mapped_column(JSON)
    charges: Mapped[list]=mapped_column(JSON)
    result: Mapped[dict]=mapped_column(JSON)
    existing_lot_costs: Mapped[list]=mapped_column(JSON)
    calculation_version: Mapped[int]=mapped_column(Integer,default=1)
    receipt_count: Mapped[int]=mapped_column(Integer)
    charge_count: Mapped[int]=mapped_column(Integer)
    total_purchase_cost: Mapped[Decimal]=mapped_column(Numeric(18,2))
    total_additional_cost: Mapped[Decimal]=mapped_column(Numeric(18,2))
    total_cost: Mapped[Decimal]=mapped_column(Numeric(18,2))
    preview_hash: Mapped[str]=mapped_column(String(64))
    request_hash: Mapped[str]=mapped_column(String(64))
    idempotency_key: Mapped[str]=mapped_column(String(100))


def immutable(*_):raise ValueError('Lot charge allocations are append-only')


event.listen(LotChargeAllocation,'before_update',immutable)
event.listen(LotChargeAllocation,'before_delete',immutable)
