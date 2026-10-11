from sqlalchemy import Integer,JSON,String,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,Entity


class PromptFamily(Entity,Base):
    __tablename__='prompt_families'
    __table_args__=(UniqueConstraint('tenant_id','code'),)
    code:Mapped[str]=mapped_column(String(80))
    task_code:Mapped[str]=mapped_column(String(60))
    data_class:Mapped[str]=mapped_column(String(20))
    title:Mapped[str]=mapped_column(String(200))
    latest_revision:Mapped[int]=mapped_column(Integer,default=1)
    active_version_id:Mapped[str|None]=mapped_column(String,nullable=True)
    version:Mapped[int]=mapped_column(Integer,default=1)


class PromptVersion(Entity,Base):
    __tablename__='prompt_versions'
    __table_args__=(UniqueConstraint('tenant_id','family_id','revision'),)
    family_id:Mapped[str]=mapped_column(String,index=True)
    revision:Mapped[int]=mapped_column(Integer)
    template:Mapped[str]=mapped_column(String(20000))
    output_schema:Mapped[dict]=mapped_column(JSON)
    examples:Mapped[list]=mapped_column(JSON)
    prompt_hash:Mapped[str]=mapped_column(String(64))
    creator:Mapped[str]=mapped_column(String)


class PromptEvalRun(Entity,Base):
    __tablename__='prompt_eval_runs'
    prompt_version_id:Mapped[str]=mapped_column(String,index=True)
    prompt_hash:Mapped[str]=mapped_column(String(64))
    config_fingerprint:Mapped[str]=mapped_column(String(64))
    fixture_hash:Mapped[str]=mapped_column(String(64))
    metrics:Mapped[dict]=mapped_column(JSON)
    cases:Mapped[list]=mapped_column(JSON)
    actor:Mapped[str]=mapped_column(String)
