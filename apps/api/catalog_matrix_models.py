"""Catalog code reservations and retries for the owner's matrix import."""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


class SKUCodeAlias(Base):
    __tablename__ = 'sku_code_aliases'
    __table_args__ = (Index('ix_sku_code_aliases_sku', 'tenant_id', 'sku_id'),)

    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    sku_id: Mapped[str] = mapped_column(ForeignKey('skus.id', ondelete='CASCADE'))
    replaced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    replaced_by: Mapped[str] = mapped_column(String)
    source: Mapped[str] = mapped_column(String(64))


class CatalogMatrixPreview(Base):
    __tablename__ = 'catalog_matrix_previews'

    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    actor: Mapped[str] = mapped_column(String, primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    parsed: Mapped[dict] = mapped_column(JSON)


class CatalogMatrixBatch(Base):
    __tablename__ = 'catalog_matrix_batches'

    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    actor: Mapped[str] = mapped_column(String, primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(100), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSON)
