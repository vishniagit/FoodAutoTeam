"""Provision website short links alongside explicit settings changes."""
from sqlalchemy import select

from ..marketing_models import ShortLink
from . import calc_settings, marketing_links, site_api


def refresh(db, user, sku_ids=None, *, enabled=None):
    tenant = user['tenant_id']
    if enabled is None:
        enabled = calc_settings.get(db, tenant, 'site.track_clicks')
    if not enabled:
        return
    db.flush()
    catalog = site_api.Catalog(db, tenant, ['catalog'], sku_ids=sku_ids)
    marketing_links.transaction_lock(db, tenant)
    existing = set(db.execute(select(ShortLink.sku_id, ShortLink.provider, ShortLink.target_url).where(
        ShortLink.tenant_id == tenant, ShortLink.label == site_api.SITE_LINK_LABEL, ShortLink.placement_id.is_(None),
        ShortLink.auto.is_(False))))
    for sku, saved in catalog.rows:
        for provider, offer in catalog.selected_cards(sku, saved).items():
            if provider not in site_api.SOURCE_TRACKING_PROVIDERS:
                continue
            target = site_api.card_url(provider, offer.external_sku, {})
            if target and (sku.id, provider, target) not in existing:
                marketing_links.create(db, user, sku.id, provider, (offer.external_sku, target), label=site_api.SITE_LINK_LABEL)
