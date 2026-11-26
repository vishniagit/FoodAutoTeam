"""Deterministic assortment import. Fuzzy names are suggestions, never identity."""
import re
from difflib import SequenceMatcher
from decimal import Decimal
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from . import product_policy_defaults
from ..models import SKU
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplacePage as Page, MarketplaceJob as Job
from ..connectors.marketplace_work import content_row
from .catalog_code_reservation import canonical_code, guard_codes, writer_lease
from .operations import claim, resolve_task
from .audit import log
from . import core_field_provenance as provenance

DEMO_CODES = {f'ST-{index:03d}' for index in range(1, 7)}


def valid_ean(value):
    value = str(value)
    return len(value) == 13 and value.isascii() and value.isdigit() and (-sum(int(d)*(1 if i%2 == 0 else 3) for i,d in enumerate(value[:12])))%10 == int(value[-1])


def normalized(value):
    return ' '.join(re.findall(r'\w+', value.casefold()))


def suggestions(offer, skus):
    title = normalized(offer.name)
    matches = [(SequenceMatcher(None, title, normalized(s.name)).ratio(), s) for s in skus if title]
    return [{'id':s.id,'code':s.code,'name':s.name,'similarity':round(score,3)} for score,s in sorted(matches,key=lambda x:(-x[0],x[1].code))[:3] if score >= .9]


def same_item(offer, sku):
    """An offer whose seller article is the SKU code is that SKU, one to one."""
    if offer.unit_factor is not None or offer.article.strip().upper() != sku.code.strip().upper(): return False
    offer.unit_factor, offer.packaging = 1, 'single'
    return True


def import_assortment(db, tenant, *, actor_id='system:assortment', archive_demo=False):
    """Caller commits or rolls back the entire operation, including dry-run."""
    writer_lease(db)
    user = {'id':actor_id,'tenant_id':tenant,'roles':['admin']}
    accounts = {a.id:a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    source_cards = {}
    for account_id,payload in db.execute(select(Job.account_id,Page.payload).join(Job,(Job.id == Page.job_id)&(Job.tenant_id == Page.tenant_id)).where(Page.tenant_id == tenant,Job.kind == 'catalog').order_by(Page.created_at)):
        for raw in payload:
            if content_row(raw): continue  # Ozon card content, not a listing row
            identities = {str(raw.get('nmID') or raw.get('sku') or (raw.get('offer') or {}).get('offerId') or '')}
            identities.update(str(source.get('sku')) for source in raw.get('sources',[]) if source.get('sku'))
            for external in identities:
                source_cards[(account_id,external)] = raw
    offers = list(db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.account_id.in_(accounts)).order_by(Offer.article,Offer.id).with_for_update()))
    skus = list(db.scalars(select(SKU).where(SKU.tenant_id == tenant)))
    by_code = {}
    by_ean = {}
    for sku in skus:
        by_code.setdefault(sku.code.strip().upper(), []).append(sku)
        if sku.ean: by_ean.setdefault(sku.ean, []).append(sku)
    report = {'tenant_id':tenant,'offers':len(offers),'created':0,'linked':0,'already_linked':0,'archived_demo':0,'needs_decision':[],'bundles':[]}
    report['units_confirmed'] = 0
    for offer in offers:
        if offer.sku_id:
            linked = next((s for s in skus if s.id == offer.sku_id), None)
            if linked:
                report['already_linked'] += 1
                if same_item(offer, linked): report['units_confirmed'] += 1
            else: report['needs_decision'].append({'offer_id':offer.id,'reason':'invalid_existing_link'})
            continue
        article = offer.article.strip().upper()
        exact = by_code.get(article, [])
        barcode_matches = {s.id:s for barcode in offer.barcodes for s in by_ean.get(str(barcode), [])}
        # Conflicting identifiers require a human even if the article matches.
        if len(exact) > 1 or len(barcode_matches) > 1 or exact and barcode_matches and exact[0].id not in barcode_matches:
            report['needs_decision'].append({'offer_id':offer.id,'reason':'conflicting_identifiers'})
            continue
        sku = exact[0] if exact else next(iter(barcode_matches.values()), None)
        if sku is None:
            try: code = canonical_code(article)
            except HTTPException:
                report['needs_decision'].append({'offer_id':offer.id,'reason':'missing_or_invalid_article','suggestions':suggestions(offer,skus)})
                continue
            if not offer.name.strip():
                report['needs_decision'].append({'offer_id':offer.id,'reason':'missing_title'})
                continue
            guard_codes(db,tenant,[code])
            group = [o for o in offers if o.article.strip().upper() == article]
            name = max((o.name.strip() for o in group),key=len)[:200]
            barcodes = sorted({str(b) for o in group for b in o.barcodes if valid_ean(b)})
            ean = next((b for b in barcodes if b not in by_ean),None)
            raw = next((source_cards[(o.account_id,o.external_sku)] for o in group if accounts[o.account_id].provider == 'wb' and (o.account_id,o.external_sku) in source_cards), source_cards.get((offer.account_id,offer.external_sku),{}))
            photos = raw.get('photos') or []
            photo = (photos[0].get('big') or photos[0].get('c246x328')) if photos and isinstance(photos[0],dict) else None
            if photo and (not photo.startswith('https://') or len(photo)>2000): photo = None
            bundle = bool(re.search(r'набор|ассорти|комплект',name,re.I))
            # Only archived marketplace cards (Ozon is_archived): the product
            # carries their past sales but is not in work.
            archived = all(source_cards.get((o.account_id,o.external_sku),{}).get('is_archived') for o in group)
            sku = product_policy_defaults.initialize(db, SKU(tenant_id=tenant,code=code,name=name,category=str(raw.get('subjectName') or 'Без категории')[:100],brand=str(raw.get('brand') or '')[:120],ean=ean,
                      stock=0,price=Decimal(0),cost=Decimal(0),channels=sorted({{'wb':'WB','ozon':'Ozon','ym':'Яндекс Маркет'}.get(accounts[o.account_id].provider,accounts[o.account_id].provider) for o in group}),status='archived' if archived else 'active'))
            db.add(sku); db.flush()
            from ..workspace_v2_models import WorkspaceProductDetail
            db.add(WorkspaceProductDetail(tenant_id=tenant,sku_id=sku.id,is_bundle=bundle,photo_url=photo))
            skus.append(sku); by_code[code] = [sku]
            if ean: by_ean.setdefault(ean,[]).append(sku)
            report['created'] += 1
            for key in ('name','ean','channels','brand','category'):
                state = provenance.actual(db,user,sku.id,key)
                provenance.save(db,user,sku.id,key,provenance.Input(version=0,sku_version=sku.version,
                    field_value_hash=state['field_value_hash'],owner_role='product_manager',source_system=accounts[offer.account_id].provider,
                    source_ref='marketplace offer '+offer.id,effective_on=provenance.now().date(),idempotency_key=str(uuid4())))
            log(db,user,'assortment.sku_created',{'id':sku.id,'code':code,'offer_id':offer.id})
            if bundle: report['bundles'].append({'sku_id':sku.id,'code':code,'name':name,'requires_bom':True})
        claim(db,offer,offer.version)
        offer.sku_id = sku.id
        # Pack multiplier is unknown until reviewed unless the SKU is this very
        # marketplace item (same seller article); never inferred from a name.
        offer.confirmed_by = actor_id
        if same_item(offer, sku): report['units_confirmed'] += 1
        report['linked'] += 1
        resolve_task(db,tenant,'marketplace_mapping',offer.id)
        log(db,user,'assortment.offer_linked',{'offer_id':offer.id,'sku_id':sku.id,'method':'article' if exact else 'ean' if barcode_matches else 'created'})
    if archive_demo:
        for sku in skus:
            if sku.code in DEMO_CODES and sku.status != 'archived':
                claim(db,sku,sku.version); sku.status = 'archived'; report['archived_demo'] += 1
                log(db,user,'assortment.demo_archived',{'id':sku.id,'code':sku.code})
    from ..workspace_v2_models import WorkspaceSignalRule
    from .workspace_signals import CATALOG
    existing = set(db.scalars(select(WorkspaceSignalRule.code).where(WorkspaceSignalRule.tenant_id == tenant)))
    for code,definition in CATALOG.items():
        if code not in existing:
            db.add(WorkspaceSignalRule(tenant_id=tenant,code=code,mode='active',config=dict(definition['config'])))
    db.flush()
    return report
