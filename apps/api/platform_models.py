"""Platform preferences and durable, credential-free login throttling."""
from datetime import datetime
from sqlalchemy import JSON, DateTime, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, now


class PlatformUserPrefs(Base):
    __tablename__ = 'platform_user_prefs'
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    subject: Mapped[str] = mapped_column(String(200), primary_key=True)
    prefs: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), 'postgresql'), default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class PlatformLoginAttempt(Base):
    __tablename__ = 'platform_login_attempts'
    __table_args__ = (
        Index('ix_platform_login_attempt_login_time', 'login_hash', 'created_at'),
        Index('ix_platform_login_attempt_ip_time', 'ip_hash', 'created_at'),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    login_hash: Mapped[str] = mapped_column(String(64))
    ip_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
