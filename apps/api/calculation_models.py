"""Source evidence, dated costs and immutable calculations for the team workspace."""
from datetime import date
from decimal import Decimal
from sqlalchemy import Date, Integer, JSON, Numeric, String, UniqueConstraint, Index, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class CalculationImport(Entity, Base):
    __tablename__ = 'calculation_imports'
    __table_args__ = (UniqueConstraint('tenant_id', 'fingerprint'),)
    name: Mapped[str] = mapped_column(String(200))
    source_ref: Mapped[str] = mapped_column(String(1000))
    fingerprint: Mapped[str] = mapped_column(String(64))
    metadata_snapshot: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(String(200))


class CalculationSourceRow(Entity, Base):
    __tablename__ = 'calculation_source_rows'
    __table_args__ = (UniqueConstraint('tenant_id', 'import_id', 'position'),
                     Index('ix_calculation_rows_scope', 'tenant_id', 'kind', 'status', 'id'))
    import_id: Mapped[str] = mapped_column(String)
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(30))
    sheet: Mapped[str] = mapped_column(String(200))
    source_line: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON)
    issues: Mapped[list] = mapped_column(JSON)
    sku_id: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default='review')
    version: Mapped[int] = mapped_column(Integer, default=1)
    resolution: Mapped[dict] = mapped_column(JSON, default=dict)


class ProductCostVersion(Entity, Base):
    __tablename__ = 'product_cost_versions'
    __table_args__ = (UniqueConstraint('tenant_id', 'sku_id', 'version'),
                     UniqueConstraint('tenant_id', 'request_key'),
                     Index('ix_product_cost_date', 'tenant_id', 'sku_id', 'effective_on'))
    sku_id: Mapped[str] = mapped_column(String)
    version: Mapped[int] = mapped_column(Integer)
    effective_on: Mapped[date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(20))
    unit: Mapped[str] = mapped_column(String(100))
    currency: Mapped[str] = mapped_column(String(3), default='RUB')
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    source_ref: Mapped[str] = mapped_column(String(1000))
    source_row_id: Mapped[str | None] = mapped_column(String, nullable=True)
    lines: Mapped[list] = mapped_column(JSON)
    snapshot: Mapped[dict] = mapped_column(JSON)
    request_key: Mapped[str] = mapped_column(String(64))
    request_hash: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(200))


class CalculationRecord(Entity, Base):
    __tablename__ = 'calculation_records'
    __table_args__ = (UniqueConstraint('tenant_id', 'request_key'),
                     Index('ix_calculation_records_sku', 'tenant_id', 'sku_id', 'created_at'))
    sku_id: Mapped[str | None] = mapped_column(String, nullable=True)
    kind: Mapped[str] = mapped_column(String(30))
    request_key: Mapped[str] = mapped_column(String(64))
    request_hash: Mapped[str] = mapped_column(String(64))
    fingerprint: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(String(200))


def immutable(*_):
    raise ValueError('Calculation evidence is append-only')


for model in (CalculationImport, ProductCostVersion, CalculationRecord):
    event.listen(model, 'before_update', immutable)
    event.listen(model, 'before_delete', immutable)
