"""Tenant role overrides. Built-in defaults need no stored row."""
from datetime import datetime
from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, now


class RolePolicy(Base):
    __tablename__ = 'role_policies'
    __table_args__ = (CheckConstraint('version > 0', name='ck_role_policy_version'),)
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    code: Mapped[str] = mapped_column(String(80), primary_key=True)
    label: Mapped[str] = mapped_column(String(120))
    base_role: Mapped[str] = mapped_column(String(40))
    grants: Mapped[list] = mapped_column(JSON, default=list)
    denies: Mapped[list] = mapped_column(JSON, default=list)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
