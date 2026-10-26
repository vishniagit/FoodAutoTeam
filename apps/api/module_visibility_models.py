from sqlalchemy import Integer, JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class ModuleVisibility(Entity, Base):
    __tablename__ = 'module_visibility'
    __table_args__ = (UniqueConstraint('tenant_id', name='uq_module_visibility_tenant'),)
    hidden_modules: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
