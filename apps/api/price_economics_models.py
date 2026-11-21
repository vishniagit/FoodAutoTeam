"""Manual platform-specific price economics and immutable recommendations."""
from datetime import date,datetime
from decimal import Decimal
from sqlalchemy import Boolean,Date,DateTime,event,Index,Integer,JSON,Numeric,String,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,Entity,now


class PriceEconomicsPolicy(Entity,Base):
    __tablename__='price_economics_policies'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','system',name='uq_price_economics_platform'),)
    sku_id: Mapped[str]=mapped_column(String)
    system: Mapped[str]=mapped_column(String(10))
    version: Mapped[int]=mapped_column(Integer,default=1)
    enabled: Mapped[bool]=mapped_column(Boolean,default=False)
    fees_pct: Mapped[Decimal]=mapped_column(Numeric(8,4))
    ad_pct: Mapped[Decimal]=mapped_column(Numeric(8,4))
    logistics_per_unit: Mapped[Decimal]=mapped_column(Numeric(18,2))
    storage_per_unit: Mapped[Decimal | None]=mapped_column(Numeric(18,2),nullable=True)
    fact_source: Mapped[dict | None]=mapped_column(JSON,nullable=True)
    fee_source_ref: Mapped[str]=mapped_column(String(500))
    ad_source_ref: Mapped[str]=mapped_column(String(500))
    logistics_source_ref: Mapped[str]=mapped_column(String(500))
    cost_source_ref: Mapped[str]=mapped_column(String(500))
    effective_from: Mapped[date]=mapped_column(Date)
    effective_until: Mapped[date | None]=mapped_column(Date,nullable=True)


class PriceRecommendationEvidence(Base):
    __tablename__='price_recommendation_evidence'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','system','business_date','policy_version','source_hash',name='uq_price_recommendation_source'),
        Index('ix_price_recommendation_history','tenant_id','sku_id','system','created_at','id'))
    id: Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id: Mapped[str]=mapped_column(String,index=True)
    sku_id: Mapped[str]=mapped_column(String)
    system: Mapped[str]=mapped_column(String(10))
    policy_version: Mapped[int]=mapped_column(Integer)
    business_date: Mapped[date]=mapped_column(Date)
    source_hash: Mapped[str]=mapped_column(String(64))
    preview_hash: Mapped[str]=mapped_column(String(64))
    source_snapshot: Mapped[dict]=mapped_column(JSON)
    result: Mapped[dict]=mapped_column(JSON)
    state: Mapped[str]=mapped_column(String(40))
    actor: Mapped[str]=mapped_column(String(200))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)


def immutable(*_):raise ValueError('Price recommendation evidence is append-only')


event.listen(PriceRecommendationEvidence,'before_update',immutable)
event.listen(PriceRecommendationEvidence,'before_delete',immutable)
