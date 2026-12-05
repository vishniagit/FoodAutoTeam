"""Credentials and delivery state for external integrations."""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity


class ReadToken(Entity, Base):
    __tablename__ = 'external_read_tokens'

    name: Mapped[str] = mapped_column(String(100))
    prefix: Mapped[str] = mapped_column(String(6))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    owner_id: Mapped[str] = mapped_column(String)
    owner_roles: Mapped[list] = mapped_column(JSON)
    scopes: Mapped[list] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_times: Mapped[list] = mapped_column(JSON, default=list)


class Webhook(Entity, Base):
    __tablename__ = 'external_webhooks'

    name: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(String(2048))
    events: Mapped[list] = mapped_column(JSON)
    secret: Mapped[str] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)


class WebhookDelivery(Entity, Base):
    __tablename__ = 'external_webhook_deliveries'
    __table_args__ = (
        Index('ix_external_webhook_due', 'status', 'next_at'),
        Index('ix_external_webhook_history', 'tenant_id', 'webhook_id', 'created_at'),
    )

    webhook_id: Mapped[str] = mapped_column(ForeignKey('external_webhooks.id', ondelete='CASCADE'))
    event: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default='pending')
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    code: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(30))


class WebhookAttempt(Entity, Base):
    __tablename__ = 'external_webhook_attempts'
    __table_args__ = (Index('ix_external_webhook_attempt_log', 'tenant_id', 'webhook_id', 'created_at'),)

    webhook_id: Mapped[str] = mapped_column(ForeignKey('external_webhooks.id', ondelete='CASCADE'))
    delivery_id: Mapped[str] = mapped_column(ForeignKey('external_webhook_deliveries.id', ondelete='CASCADE'), index=True)
    status: Mapped[str] = mapped_column(String(20))
    code: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(30))


class PushDevice(Entity, Base):
    __tablename__ = 'external_push_devices'
    __table_args__ = (UniqueConstraint('endpoint_hash', name='uq_external_push_endpoint'),)

    subject: Mapped[str] = mapped_column(String, index=True)
    roles: Mapped[list] = mapped_column(JSON)
    endpoint: Mapped[str] = mapped_column(String(2048))
    endpoint_hash: Mapped[str] = mapped_column(String(64))
    p256dh: Mapped[str] = mapped_column(String(100))
    auth: Mapped[str] = mapped_column(String(32))
    user_agent: Mapped[str] = mapped_column(String(400))
    last_delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failures: Mapped[int] = mapped_column(Integer, default=0, server_default='0')


class PushReceipt(Base):
    __tablename__ = 'external_push_receipts'

    device_id: Mapped[str] = mapped_column(ForeignKey('external_push_devices.id', ondelete='CASCADE'), primary_key=True)
    notification_id: Mapped[str] = mapped_column(ForeignKey('notifications.id', ondelete='CASCADE'),
                                                primary_key=True, index=True)
    event_count: Mapped[int] = mapped_column(Integer)


class PushPreference(Entity, Base):
    __tablename__ = 'external_push_preferences'
    __table_args__ = (UniqueConstraint('tenant_id', 'subject', name='uq_external_push_preference'),)

    subject: Mapped[str] = mapped_column(String)
    quiet_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
