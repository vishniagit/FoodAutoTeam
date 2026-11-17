"""Saved views of registries and tenant-defined custom fields (release 9)."""
from sqlalchemy import JSON, Boolean, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity


class SavedView(Entity, Base):
    """A named registry state (columns, filters, sort, grouping): personal or shared."""
    __tablename__ = 'saved_views'
    __table_args__ = (Index('ix_saved_views_registry', 'tenant_id', 'registry', 'position'),)
    # Attribute `registry` is reserved by SQLAlchemy; the column keeps that name.
    kind: Mapped[str] = mapped_column('registry', String(40))
    name: Mapped[str] = mapped_column(String(80))
    owner_id: Mapped[str] = mapped_column(String(200))
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    position: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)


class CustomField(Entity, Base):
    """A field the company adds to products, tasks, suppliers or expenses."""
    __tablename__ = 'custom_fields'
    __table_args__ = (UniqueConstraint('tenant_id', 'entity', 'key', name='uq_custom_field_key'),)
    entity: Mapped[str] = mapped_column(String(20))
    key: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(80))
    type: Mapped[str] = mapped_column(String(12))
    options: Mapped[list] = mapped_column(JSON, default=list)
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    # For tasks: a company task type code, so the field shows only on that type.
    scope: Mapped[str | None] = mapped_column(String(40), nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[str] = mapped_column(String(200))


class CustomFieldValue(Entity, Base):
    __tablename__ = 'custom_field_values'
    __table_args__ = (UniqueConstraint('tenant_id', 'field_id', 'object_id', name='uq_custom_field_value'),
                      Index('ix_custom_field_values_object', 'tenant_id', 'entity', 'object_id'))
    entity: Mapped[str] = mapped_column(String(20))
    field_id: Mapped[str] = mapped_column(String)
    object_id: Mapped[str] = mapped_column(String)
    value: Mapped[object | None] = mapped_column(JSON, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[str] = mapped_column(String(200))
