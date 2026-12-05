from datetime import datetime
from decimal import Decimal
from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class AIRouteConfig(Entity, Base):
    __tablename__='ai_routes'
    __table_args__=(UniqueConstraint('tenant_id','task_code','data_class'),)
    task_code:Mapped[str]=mapped_column(String(60))
    data_class:Mapped[str]=mapped_column(String(20))
    provider:Mapped[str]=mapped_column(String(60),default='local_fixture')
    model:Mapped[str]=mapped_column(String(100),default='local-test')
    region:Mapped[str]=mapped_column(String(20),default='local')
    enabled:Mapped[bool]=mapped_column(Boolean,default=False)
    timeout_seconds:Mapped[Decimal]=mapped_column(Numeric(5,2),default=Decimal('1'))
    retries:Mapped[int]=mapped_column(Integer,default=0)
    version:Mapped[int]=mapped_column(Integer,default=1)


class AIGlobalSettings(Base):
    __tablename__ = 'ai_global_settings'
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    saved_task_codes: Mapped[list[str]] = mapped_column(JSON, default=list)
    saved_route_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[str | None] = mapped_column(String)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIBudget(Entity, Base):
    __tablename__='ai_budgets'
    __table_args__=(UniqueConstraint('tenant_id','scope','scope_key'),)
    scope:Mapped[str]=mapped_column(String(20))
    scope_key:Mapped[str]=mapped_column(String(100))
    monthly_limit:Mapped[Decimal]=mapped_column(Numeric(18,4))
    monthly_limit_units:Mapped[int]=mapped_column(BigInteger,default=0,server_default='0')
    version:Mapped[int]=mapped_column(Integer,default=1)


class AIMonthLedger(Entity, Base):
    __tablename__='ai_month_ledgers'
    __table_args__=(UniqueConstraint('tenant_id','scope','scope_key','month'),)
    scope:Mapped[str]=mapped_column(String(20))
    scope_key:Mapped[str]=mapped_column(String(100))
    month:Mapped[str]=mapped_column(String(7))
    spent:Mapped[Decimal]=mapped_column(Numeric(18,4),default=Decimal('0'))
    reserved:Mapped[Decimal]=mapped_column(Numeric(18,4),default=Decimal('0'))
    spent_units:Mapped[int]=mapped_column(BigInteger,default=0,server_default='0')
    reserved_units:Mapped[int]=mapped_column(BigInteger,default=0,server_default='0')
    version:Mapped[int]=mapped_column(Integer,default=1)


class AICall(Entity, Base):
    __tablename__='ai_calls'
    __table_args__=(UniqueConstraint('tenant_id','idempotency_key'),)
    idempotency_key:Mapped[str]=mapped_column(String(120))
    request_hash:Mapped[str]=mapped_column(String(64))
    input_hash:Mapped[str]=mapped_column(String(64))
    cache_key:Mapped[str]=mapped_column(String(64))
    user_key:Mapped[str]=mapped_column(String(64))
    task_code:Mapped[str]=mapped_column(String(60))
    data_class:Mapped[str]=mapped_column(String(20))
    operation:Mapped[str]=mapped_column(String(20))
    provider:Mapped[str]=mapped_column(String(60))
    model:Mapped[str]=mapped_column(String(100))
    prompt_version:Mapped[str]=mapped_column(String(100))
    schema_hash:Mapped[str]=mapped_column(String(64))
    route_version:Mapped[int]=mapped_column(Integer)
    month:Mapped[str]=mapped_column(String(7))
    reservation:Mapped[Decimal]=mapped_column(Numeric(18,4))
    actual_cost:Mapped[Decimal]=mapped_column(Numeric(18,4),default=Decimal('0'))
    incurred_cost:Mapped[Decimal]=mapped_column(Numeric(18,4),default=Decimal('0'))
    reservation_units:Mapped[int]=mapped_column(BigInteger,default=0,server_default='0')
    actual_cost_units:Mapped[int]=mapped_column(BigInteger,default=0,server_default='0')
    incurred_cost_units:Mapped[int]=mapped_column(BigInteger,default=0,server_default='0')
    tokens:Mapped[int]=mapped_column(Integer,default=0)
    latency_ms:Mapped[int]=mapped_column(Integer,default=0)
    attempts:Mapped[int]=mapped_column(Integer,default=0)
    status:Mapped[str]=mapped_column(String(30),default='reserved')
    failure_code:Mapped[str|None]=mapped_column(String(50),nullable=True)


class AIBudgetAlert(Entity, Base):
    __tablename__='ai_budget_alerts'
    __table_args__=(UniqueConstraint('tenant_id','scope','scope_key','month'),)
    scope:Mapped[str]=mapped_column(String(20))
    scope_key:Mapped[str]=mapped_column(String(100))
    month:Mapped[str]=mapped_column(String(7))
