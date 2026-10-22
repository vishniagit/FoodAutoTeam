from datetime import datetime
from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class LocalAccount(Entity, Base):
    __tablename__ = 'local_accounts'
    __table_args__ = (UniqueConstraint('login'), UniqueConstraint('setup_token_hash'),
                      CheckConstraint('version > 0', name='ck_local_account_version'))
    login: Mapped[str] = mapped_column(String(80))
    roles: Mapped[list] = mapped_column(JSON, default=lambda: ['viewer'], server_default='["viewer"]')
    password_hash: Mapped[str | None] = mapped_column(String(300), nullable=True)
    setup_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    setup_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
