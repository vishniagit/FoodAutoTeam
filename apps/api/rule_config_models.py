"""Immutable internal rule configuration receipts."""
from datetime import datetime
from uuid import uuid4
from sqlalchemy import CheckConstraint,DateTime,DDL,Index,Integer,JSON,String,UniqueConstraint,event
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base


RuleConfigBase=Base


class RuleConfigEvidence(RuleConfigBase):
    __tablename__='rule_config_evidence'
    __table_args__=(UniqueConstraint('tenant_id','rule_id','config_version',name='uq_rule_config_version'),
        UniqueConstraint('tenant_id','rule_id','idempotency_key',name='uq_rule_config_key'),
        CheckConstraint('config_version > 0',name='ck_rule_config_version'),
        CheckConstraint("action IN ('observed_current','configured')",name='ck_rule_config_action'),
        CheckConstraint("action!='observed_current' OR (actor_hash IS NULL AND configured_at IS NULL AND config_version=1)",name='ck_rule_config_unknown_baseline'),
        CheckConstraint('length(source_note) BETWEEN 3 AND 2000',name='ck_rule_config_note_length'),
        CheckConstraint('length(snapshot_hash)=64 AND (payload_hash IS NULL OR length(payload_hash)=64) AND (actor_hash IS NULL OR length(actor_hash)=64)',name='ck_rule_config_hash_lengths'),
        CheckConstraint('idempotency_key IS NULL OR length(idempotency_key) BETWEEN 1 AND 100',name='ck_rule_config_key_length'),
        Index('ix_rule_config_history','tenant_id','rule_id','observed_at','id'))
    id:Mapped[str]=mapped_column(String(100),primary_key=True,default=lambda:str(uuid4()))
    tenant_id:Mapped[str]=mapped_column(String(100))
    rule_id:Mapped[str]=mapped_column(String(100))
    config_version:Mapped[int]=mapped_column(Integer)
    action:Mapped[str]=mapped_column(String(30))
    actor_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    observed_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    configured_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    source_note:Mapped[str]=mapped_column(String(2000))
    snapshot:Mapped[dict]=mapped_column(JSON)
    snapshot_hash:Mapped[str]=mapped_column(String(64))
    payload_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    idempotency_key:Mapped[str|None]=mapped_column(String(100),nullable=True)


def immutable(*_):raise ValueError('Rule configuration evidence is append-only')


event.listen(RuleConfigEvidence,'before_update',immutable)
event.listen(RuleConfigEvidence,'before_delete',immutable)
for verb in ('UPDATE','DELETE'):
    event.listen(RuleConfigEvidence.__table__,'after_create',DDL(f"CREATE TRIGGER rule_config_no_{verb.lower()} BEFORE {verb} ON rule_config_evidence BEGIN SELECT RAISE(ABORT,'Rule configuration evidence is append-only'); END").execute_if(dialect='sqlite'))
event.listen(RuleConfigEvidence.__table__,'after_create',DDL("CREATE TRIGGER rule_config_size BEFORE INSERT ON rule_config_evidence WHEN length(CAST(NEW.snapshot AS BLOB))>16384 BEGIN SELECT RAISE(ABORT,'Rule configuration snapshot exceeds 16 KiB'); END").execute_if(dialect='sqlite'))
event.listen(RuleConfigEvidence.__table__,'after_create',DDL("""CREATE FUNCTION slim_rule_config_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP!='INSERT' THEN RAISE EXCEPTION 'Rule configuration evidence is append-only'; END IF;
 IF octet_length(NEW.snapshot::text)>16384 THEN RAISE EXCEPTION 'Rule configuration snapshot exceeds 16 KiB'; END IF;
 RETURN NEW;
END $$""").execute_if(dialect='postgresql'))
event.listen(RuleConfigEvidence.__table__,'after_create',DDL('CREATE TRIGGER rule_config_immutable BEFORE INSERT OR UPDATE OR DELETE ON rule_config_evidence FOR EACH ROW EXECUTE FUNCTION slim_rule_config_guard()').execute_if(dialect='postgresql'))
