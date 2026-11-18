"""X14 metadata only. Destination import services continue to own all writes."""
from sqlalchemy import Boolean, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class ImportTemplate(Entity, Base):
    __tablename__ = 'import_templates'
    target: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(160))
    header_signature: Mapped[list] = mapped_column(JSON)
    mapping: Mapped[dict] = mapped_column(JSON)
    transforms: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)


class ImportMappingContext(Entity, Base):
    __tablename__ = 'import_mapping_contexts'
    target: Mapped[str] = mapped_column(String(30))
    created_by: Mapped[str] = mapped_column(String(200))
    facts: Mapped[dict] = mapped_column(JSON)  # masked BEFORE persistence


class DictionaryEntry(Entity, Base):
    """Labels/order/archive for existing string keys; no invented FK catalogue."""
    __tablename__ = 'dictionary_entries'
    __table_args__ = (UniqueConstraint('tenant_id', 'kind', 'key'),)
    kind: Mapped[str] = mapped_column(String(30))
    key: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(120))
    position: Mapped[int] = mapped_column(Integer, default=0)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
