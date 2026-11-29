"""Platform preferences and durable, credential-free login throttling."""
from datetime import datetime
from sqlalchemy import JSON, CheckConstraint, DateTime, Index, String, LargeBinary, Integer, BigInteger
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


class PlatformReadCache(Base):
    __tablename__ = 'platform_read_cache'
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    watermark: Mapped[str] = mapped_column(String(64))
    payload: Mapped[bytes] = mapped_column(LargeBinary)
    size_bytes: Mapped[int] = mapped_column(Integer)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index('ix_platform_read_cache_expiry', 'expires_at'),)


class PlatformDataVersion(Base):
    __tablename__ = 'platform_data_versions'
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    domain: Mapped[str] = mapped_column(String(20), primary_key=True)
    version: Mapped[int] = mapped_column(BigInteger, default=0)


class AttentionSettings(Base):
    __tablename__ = 'platform_attention_settings'

    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    rules: Mapped[dict] = mapped_column(JSON)


class PlatformIntegrationOwner(Base):
    __tablename__ = 'platform_integration_owners'

    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    employee_id: Mapped[str | None] = mapped_column(String)
    version: Mapped[int] = mapped_column(Integer)


class PlatformCalcSetting(Base):
    __tablename__ = 'platform_calc_settings'
    __table_args__ = (CheckConstraint("scope IN ('', 'wb', 'ozon', 'ym')", name='ck_platform_calc_settings_scope'),)

    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    scope: Mapped[str] = mapped_column(String(4), primary_key=True, default='', server_default='')
    value: Mapped[object] = mapped_column(JSON, nullable=False)
    version: Mapped[int] = mapped_column(BigInteger)
    changed_by: Mapped[str] = mapped_column(String)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
