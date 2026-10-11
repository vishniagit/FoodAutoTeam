"""Independent v55 preparation metadata. Not registered in current runtime."""
from datetime import datetime
from uuid import uuid4
from sqlalchemy import String,Integer,JSON,DateTime,CheckConstraint,UniqueConstraint,Index,DDL,event
from sqlalchemy.orm import DeclarativeBase,Mapped,mapped_column


from .models import Base
FinanceMappingBase=Base


class FinanceMappingPolicy(FinanceMappingBase):
    __tablename__='manual_finance_mapping_policies'
    __table_args__=(UniqueConstraint('tenant_id','channel','account',name='uq_manual_finance_mapping_scope'),
        CheckConstraint("channel IN ('WB','Ozon','1C','manual') AND version BETWEEN 1 AND 1000000000",name='ck_manual_finance_mapping_scope'),
        CheckConstraint('length(account) BETWEEN 1 AND 120 AND length(source_note) BETWEEN 3 AND 2000 AND length(config_hash)=64',name='ck_manual_finance_mapping_text'),
        Index('ix_manual_finance_mapping_policy_page','tenant_id','created_at','id'))
    id:Mapped[str]=mapped_column(String(100),primary_key=True,default=lambda:str(uuid4()))
    tenant_id:Mapped[str]=mapped_column(String(100))
    channel:Mapped[str]=mapped_column(String(10))
    account:Mapped[str]=mapped_column(String(120))
    version:Mapped[int]=mapped_column(Integer)
    rules:Mapped[list]=mapped_column(JSON)
    source_note:Mapped[str]=mapped_column(String(2000))
    config_hash:Mapped[str]=mapped_column(String(64))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))


class Evidence:
    id:Mapped[str]=mapped_column(String(100),primary_key=True,default=lambda:str(uuid4()))
    tenant_id:Mapped[str]=mapped_column(String(100))
    policy_id:Mapped[str]=mapped_column(String(100))
    policy_version:Mapped[int]=mapped_column(Integer)
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    snapshot_hash:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    actor_hash:Mapped[str]=mapped_column(String(64))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))


class FinanceMappingConfiguration(Evidence,FinanceMappingBase):
    __tablename__='manual_finance_mapping_configurations'
    __table_args__=(UniqueConstraint('tenant_id','idempotency_key',name='uq_finance_mapping_configuration_key'),
        UniqueConstraint('tenant_id','policy_id','policy_version',name='uq_finance_mapping_configuration_version'),
        Index('ix_finance_mapping_configuration_page','tenant_id','policy_id','created_at','id'))


class FinanceMappingDecision(Evidence,FinanceMappingBase):
    __tablename__='manual_finance_mapping_decisions'
    __table_args__=(UniqueConstraint('tenant_id','idempotency_key',name='uq_finance_mapping_decision_key'),
        Index('ix_finance_mapping_decision_page','tenant_id','policy_id','created_at','id'))
    source_hash:Mapped[str]=mapped_column(String(64))
    preview_hash:Mapped[str]=mapped_column(String(64))


def immutable(*_):raise ValueError('Manual financial mapping evidence is append-only')


for model,bound in ((FinanceMappingConfiguration,65536),(FinanceMappingDecision,2097152)):
    event.listen(model,'before_update',immutable);event.listen(model,'before_delete',immutable)
    table=model.__tablename__
    for verb in ('UPDATE','DELETE'):
        event.listen(model.__table__,'after_create',DDL(f"CREATE TRIGGER {table}_no_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT,'Manual financial mapping evidence is append-only'); END").execute_if(dialect='sqlite'))
    event.listen(model.__table__,'after_create',DDL(f"CREATE TRIGGER {table}_size BEFORE INSERT ON {table} WHEN length(CAST(NEW.snapshot AS BLOB))>{bound} BEGIN SELECT RAISE(ABORT,'Manual financial mapping snapshot exceeds bound'); END").execute_if(dialect='sqlite'))
    event.listen(model.__table__,'after_create',DDL(f"CREATE FUNCTION guard_{table}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF TG_OP!='INSERT' THEN RAISE EXCEPTION 'Manual financial mapping evidence is append-only'; END IF; IF octet_length(NEW.snapshot::text)>{bound} THEN RAISE EXCEPTION 'Manual financial mapping snapshot exceeds bound'; END IF; RETURN NEW; END $$").execute_if(dialect='postgresql'))
    event.listen(model.__table__,'after_create',DDL(f'CREATE TRIGGER {table}_immutable BEFORE INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_{table}()').execute_if(dialect='postgresql'))

event.listen(FinanceMappingPolicy.__table__,'after_create',DDL("CREATE TRIGGER manual_finance_mapping_policy_guard BEFORE UPDATE ON manual_finance_mapping_policies WHEN NEW.id IS NOT OLD.id OR NEW.tenant_id IS NOT OLD.tenant_id OR NEW.channel IS NOT OLD.channel OR NEW.account IS NOT OLD.account OR NEW.created_at IS NOT OLD.created_at OR NEW.version!=OLD.version+1 OR length(CAST(NEW.rules AS BLOB))>65536 BEGIN SELECT RAISE(ABORT,'Manual mapping policy CAS or scope changed'); END").execute_if(dialect='sqlite'))
event.listen(FinanceMappingPolicy.__table__,'after_create',DDL("CREATE TRIGGER manual_finance_mapping_policy_size BEFORE INSERT ON manual_finance_mapping_policies WHEN length(CAST(NEW.rules AS BLOB))>65536 BEGIN SELECT RAISE(ABORT,'Manual mapping rules exceed bound'); END").execute_if(dialect='sqlite'))
event.listen(FinanceMappingPolicy.__table__,'after_create',DDL("CREATE TRIGGER manual_finance_mapping_policy_no_delete BEFORE DELETE ON manual_finance_mapping_policies BEGIN SELECT RAISE(ABORT,'Manual mapping policy history cannot be removed'); END").execute_if(dialect='sqlite'))
event.listen(FinanceMappingPolicy.__table__,'after_create',DDL("CREATE FUNCTION guard_manual_finance_mapping_policy() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Manual mapping policy history cannot be removed'; END IF; IF octet_length(NEW.rules::text)>65536 THEN RAISE EXCEPTION 'Manual mapping rules exceed bound'; END IF; IF TG_OP='UPDATE' AND (NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR NEW.channel IS DISTINCT FROM OLD.channel OR NEW.account IS DISTINCT FROM OLD.account OR NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.version!=OLD.version+1) THEN RAISE EXCEPTION 'Manual mapping policy CAS or scope changed'; END IF; RETURN NEW; END $$").execute_if(dialect='postgresql'))
event.listen(FinanceMappingPolicy.__table__,'after_create',DDL('CREATE TRIGGER manual_finance_mapping_policy_guard BEFORE INSERT OR UPDATE OR DELETE ON manual_finance_mapping_policies FOR EACH ROW EXECUTE FUNCTION guard_manual_finance_mapping_policy()').execute_if(dialect='postgresql'))
