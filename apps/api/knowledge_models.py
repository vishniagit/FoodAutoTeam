from datetime import date
from sqlalchemy import Integer,JSON,String,Boolean,Date,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,Entity


class KnowledgeDocument(Entity,Base):
    __tablename__='knowledge_documents'
    __table_args__=(UniqueConstraint('tenant_id','code'),)
    code:Mapped[str]=mapped_column(String(80))
    current_version_id:Mapped[str|None]=mapped_column(String,nullable=True)
    latest_revision:Mapped[int]=mapped_column(Integer,default=1)
    access_roles:Mapped[list]=mapped_column(JSON)
    archived:Mapped[bool]=mapped_column(Boolean,default=False)
    version:Mapped[int]=mapped_column(Integer,default=1)


class KnowledgeVersion(Entity,Base):
    __tablename__='knowledge_versions'
    __table_args__=(UniqueConstraint('tenant_id','document_id','revision'),)
    document_id:Mapped[str]=mapped_column(String,index=True)
    revision:Mapped[int]=mapped_column(Integer)
    title:Mapped[str]=mapped_column(String(200))
    owner:Mapped[str]=mapped_column(String(200))
    source_ref:Mapped[str]=mapped_column(String(500))
    effective_from:Mapped[date]=mapped_column(Date)
    review_on:Mapped[date]=mapped_column(Date)
    access_roles:Mapped[list]=mapped_column(JSON)
    sections:Mapped[list]=mapped_column(JSON)
    content_hash:Mapped[str]=mapped_column(String(64))
    creator:Mapped[str]=mapped_column(String)
