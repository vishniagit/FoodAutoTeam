"""Publication decisions and credentials for the company website."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity, now


class ApiClient(Entity, Base):
    __tablename__ = 'api_clients'
    key_prefix: Mapped[str] = mapped_column(String(12), index=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(8))
    purpose: Mapped[str | None] = mapped_column(String(8))
    profile: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    scopes: Mapped[list] = mapped_column(JSON)
    origins: Mapped[list] = mapped_column(JSON)
    allowed_ips: Mapped[list] = mapped_column(JSON, default=list, server_default='[]')
    rate_per_minute: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[str | None] = mapped_column(String)
    created_by: Mapped[str] = mapped_column(String)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)


class ApiClientUsage(Base):
    __tablename__ = 'api_client_usage'
    client_id: Mapped[str] = mapped_column(ForeignKey('api_clients.id', ondelete='CASCADE'), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    requests: Mapped[int] = mapped_column(Integer)
    errors: Mapped[int] = mapped_column(Integer)
    rejected: Mapped[int] = mapped_column(Integer)


class SiteProduct(Base):
    __tablename__ = 'site_products'
    __table_args__ = (UniqueConstraint('tenant_id', 'slug'),)
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    sku_id: Mapped[str] = mapped_column(String, primary_key=True)
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    slug: Mapped[str | None] = mapped_column(String(160))
    title: Mapped[str | None] = mapped_column(String(300))
    subtitle: Mapped[str | None] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(String(12000))
    photos: Mapped[list] = mapped_column(JSON, default=list)
    main_cards: Mapped[dict] = mapped_column(JSON, default=dict)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[str] = mapped_column(String)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ShopProduct(Base):
    __tablename__ = 'shop_products'
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    sku_id: Mapped[str] = mapped_column(ForeignKey('skus.id', ondelete='CASCADE'), primary_key=True)
    excluded: Mapped[bool] = mapped_column(Boolean, default=False)
    reserve_units: Mapped[int | None] = mapped_column(Integer)
    max_units: Mapped[int | None] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[str] = mapped_column(String)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class SiteCategory(Entity, Base):
    __tablename__ = 'site_categories'
    __table_args__ = (UniqueConstraint('tenant_id', 'slug'),)
    # The six initial category identifiers are shared between companies.
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    slug: Mapped[str] = mapped_column(String(160))
    name: Mapped[str] = mapped_column(String(120))
    sort: Mapped[int] = mapped_column(Integer)
    hidden: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer, default=1)


class SiteProductCategory(Base):
    __tablename__ = 'site_product_categories'
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    sku_id: Mapped[str] = mapped_column(String, primary_key=True)
    category_id: Mapped[str] = mapped_column(String, primary_key=True)


class SiteHiddenReview(Base):
    __tablename__ = 'site_hidden_reviews'
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    review_id: Mapped[str] = mapped_column(String, primary_key=True)
    hidden: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer, default=1)


class SiteProfile(Base):
    __tablename__ = 'site_profiles'
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    brand: Mapped[str] = mapped_column(String(120))
    links: Mapped[dict] = mapped_column(JSON)
    facts: Mapped[list] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ProductTag(Entity, Base):
    __tablename__ = 'product_tags'
    __table_args__ = (UniqueConstraint('tenant_id', 'slug'),)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(160))
    color: Mapped[str] = mapped_column(String(20))
    on_site: Mapped[bool] = mapped_column(Boolean)
    hidden: Mapped[bool] = mapped_column(Boolean)
    sort: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)


class ProductTagAssignment(Base):
    __tablename__ = 'product_tag_assignments'
    tenant_id: Mapped[str] = mapped_column(String, primary_key=True)
    sku_id: Mapped[str] = mapped_column(String, primary_key=True)
    tag_id: Mapped[str] = mapped_column(String, primary_key=True)
