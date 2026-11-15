"""Explicitly published, metadata-free copies of tenant-owned design assets."""
from datetime import datetime
from uuid import uuid4
from sqlalchemy import CheckConstraint, DateTime, Index, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, now


class PublishedMedia(Base):
    __tablename__ = 'published_media'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'sha256', name='uq_published_media_content'),
        UniqueConstraint('token', name='uq_published_media_token'),
        Index('ix_published_media_asset', 'tenant_id', 'asset_id'),
        CheckConstraint("content_type IN ('image/png', 'image/jpeg')", name='ck_published_media_type'),
        CheckConstraint('bytes > 0 AND bytes <= 10000000 AND width >= 32 AND height >= 32', name='ck_published_media_size'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String)
    asset_id: Mapped[str] = mapped_column(String)
    token: Mapped[str] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64))
    content_type: Mapped[str] = mapped_column(String(40))
    bytes: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    published_by: Mapped[str] = mapped_column(String(200))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
