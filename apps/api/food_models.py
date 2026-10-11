"""Human supplied technical facts, separate from purchasing policy."""
from decimal import Decimal
from sqlalchemy import JSON, Boolean, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class FoodSpecification(Entity, Base):
    __tablename__ = 'food_specifications'
    __table_args__ = (UniqueConstraint('tenant_id', 'sku_id'),)
    sku_id: Mapped[str] = mapped_column(String)
    version: Mapped[int] = mapped_column(Integer, default=1)
    ingredients: Mapped[str | None] = mapped_column(String(4000), nullable=True)
    allergens: Mapped[list | None] = mapped_column(JSON, nullable=True)
    energy_kcal: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    protein_g: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    fat_g: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    carbs_g: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    net_weight_g: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    shelf_life_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    storage: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    manufacturer_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    manufacturer_address: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    source_note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    facts_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
