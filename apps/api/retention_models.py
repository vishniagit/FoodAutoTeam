from datetime import datetime
from sqlalchemy import Boolean,DateTime,Integer,JSON,String,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,Entity

class RetentionPolicy(Entity,Base):
    __tablename__='retention_policies'
    __table_args__=(UniqueConstraint('tenant_id'),)
    enabled:Mapped[bool]=mapped_column(Boolean,default=False)
    days:Mapped[int]=mapped_column(Integer,default=30)
    batch_size:Mapped[int]=mapped_column(Integer,default=100)
    version:Mapped[int]=mapped_column(Integer,default=1)

class RetentionPlan(Entity,Base):
    __tablename__='retention_plans'
    policy_version:Mapped[int]=mapped_column(Integer)
    cutoff:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    selected_ids:Mapped[list]=mapped_column(JSON,default=list)
    eligible_count:Mapped[int]=mapped_column(Integer)
    state:Mapped[str]=mapped_column(String(20),default='previewed')
    version:Mapped[int]=mapped_column(Integer,default=1)

class RetentionExecution(Entity,Base):
    __tablename__='retention_executions'
    __table_args__=(UniqueConstraint('tenant_id','idempotency_key'),UniqueConstraint('tenant_id','plan_id'))
    plan_id:Mapped[str]=mapped_column(String,index=True)
    idempotency_key:Mapped[str]=mapped_column(String(100))
    request_hash:Mapped[str]=mapped_column(String(64))
    cutoff:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    deleted_count:Mapped[int]=mapped_column(Integer)
    selected_count:Mapped[int]=mapped_column(Integer)
    policy_version:Mapped[int]=mapped_column(Integer)
