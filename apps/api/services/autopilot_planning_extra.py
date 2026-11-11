"""Content, ad and shipment decisions reuse the registered product sources."""
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from sqlalchemy import select, func
from ..workspace_models import ContentCard, Receipt, PurchaseOrder, QualityDocument
from ..food_models import FoodSpecification
from ..shipment_models import ShipmentPlan
from ..marketplace_work_models import MarketplaceFact as Fact, MarketplaceStream as Stream, MarketplaceJob as Job
from .autopilot_planning import decision
from .marketplace_work import coverage, instant
from .marketplace_data_policy import business_day
from .offer_units import confirmed_factor


def plan(db, policy, sku, account, offer, state, settings, at):
    day = business_day(at)
    target = account.id + ':' + (offer.external_sku if offer else sku.id)
    snapshot = state['snapshot']
    if not offer or confirmed_factor(offer) is None:
        return [decision(target, sku.name, snapshot, reason='mapping_unconfirmed', blocked=True)]
    if policy.kind == 'content':
        card = db.scalar(select(ContentCard).where(ContentCard.tenant_id == policy.tenant_id,
            ContentCard.sku_id == sku.id, ContentCard.channel == {'wb': 'WB', 'ozon': 'Ozon'}[policy.provider])
            .order_by(ContentCard.updated_at.desc(), ContentCard.id).limit(1))
        snapshot = {**snapshot, 'card': {'id': card.id, 'version': card.version, 'status': card.status,
            'title': card.title, 'description': card.description, 'facts': card.facts} if card else None}
        approved = bool(card and card.status == 'approved' and card.approved_by)
        food = db.scalar(select(FoodSpecification).where(FoodSpecification.tenant_id == policy.tenant_id,
            FoodSpecification.sku_id == sku.id))
        documents = list(db.scalars(select(QualityDocument).where(QualityDocument.tenant_id == policy.tenant_id,
            QualityDocument.sku_id == sku.id, QualityDocument.kind.in_(('declaration', 'certificate')),
            QualityDocument.valid_from <= day, QualityDocument.valid_until >= day)))
        snapshot['compliance'] = {'food_version': food.version if food else None,
            'food_confirmed': bool(food and food.facts_confirmed),
            'documents': sorted([[d.id, d.number, str(d.valid_from), str(d.valid_until), d.file_ref] for d in documents])}
        reason = 'content_ready' if approved else 'content_unapproved'
        if approved:
            if not food or not food.facts_confirmed:
                reason = 'food_facts_unconfirmed'
            elif not documents:
                reason = 'quality_documents_missing'
            elif instant(food.updated_at) > instant(card.updated_at) or any(instant(d.updated_at) > instant(card.updated_at) for d in documents):
                reason = 'content_sources_newer_than_approval'
        return [decision(target, 'Опубликовать контент: ' + sku.name, snapshot,
            {'external_sku': offer.external_sku, 'offer_id': offer.article,
             'card_id': card.id if card else None, 'title': card.title if card else '', 'description': card.description if card else ''},
            reason=reason, blocked=reason != 'content_ready' or bool(state['price_reasons']))]
    if policy.kind == 'ads':
        start = day - timedelta(days=7)
        stream = db.scalar(select(Stream).where(Stream.tenant_id == policy.tenant_id,
            Stream.account_id == account.id, Stream.kind == 'ads'))
        jobs = list(db.scalars(select(Job).where(Job.tenant_id == policy.tenant_id,
            Job.account_id == account.id, Job.kind == 'ads', Job.status == 'done', Job.since <= day, Job.until >= start)))
        if not stream or not stream.last_success_at or instant(stream.last_success_at) < at - timedelta(hours=26) or not coverage(jobs, start, day-timedelta(days=1)):
            return [decision(target, 'Проверить рекламу: ' + sku.name, snapshot, reason='ad_statistics_missing', blocked=True)]
        rows = list(db.execute(select(Fact.category, func.sum(Fact.amount)).where(Fact.tenant_id == policy.tenant_id,
            Fact.account_id == account.id, Fact.external_sku == offer.external_sku,
            Fact.kind == 'ads', Fact.day >= start, Fact.day < day).group_by(Fact.category)))
        if not rows:
            return [decision(target, 'Проверить рекламу: ' + sku.name, snapshot, reason='ad_statistics_missing', blocked=True)]
        revenue = db.scalar(select(func.sum(Fact.amount)).where(Fact.tenant_id == policy.tenant_id,
            Fact.account_id == account.id, Fact.external_sku == offer.external_sku, Fact.kind == 'sales',
            Fact.day >= start, Fact.day < day))
        result = []
        for campaign, spend in rows:
            spend = Decimal(spend or 0)
            drr = spend * 100 / Decimal(revenue) if revenue and revenue > 0 else None
            over = spend >= settings.min_ad_spend and (drr is None or drr > settings.max_drr_pct)
            empty = state['stock'] == 0 and not state['supply_reasons']
            action_snapshot = {**snapshot, 'campaign': campaign, 'spend': str(spend),
                               'revenue': str(revenue) if revenue is not None else None, 'since': str(start)}
            campaign_products = set(db.scalars(select(Fact.external_sku).where(Fact.tenant_id == policy.tenant_id,
                Fact.account_id == account.id, Fact.category == campaign, Fact.kind == 'ads',
                Fact.day >= start, Fact.day < day).distinct()))
            shared = len(campaign_products) > 1
            action_snapshot['campaign_products'] = sorted(campaign_products)
            result.append(decision(account.id + ':' + campaign, 'Реклама: ' + sku.name, action_snapshot,
                {'campaign_id': campaign, 'operation': 'pause'},
                reason='ad_campaign_shared' if shared else 'ad_stock_empty' if empty else 'ad_spend_excessive' if over else 'no_action_needed',
                blocked=shared or bool(state['price_reasons'])))
        return result
    # An internal shipment plan does not attest a booked marketplace slot.
    daily = Decimal(state['daily'])
    units = int((daily * settings.target_stock_days - Decimal(state['stock'] or 0)).to_integral_value(rounding=ROUND_CEILING))
    lots = list(db.scalars(select(Receipt).where(Receipt.tenant_id == policy.tenant_id,
        Receipt.quarantined.is_(False), Receipt.expires_on >= day + timedelta(days=settings.min_shelf_days),
        Receipt.remaining > 0).join(PurchaseOrder, PurchaseOrder.id == Receipt.order_id)
        .where(PurchaseOrder.sku_id == sku.id, PurchaseOrder.tenant_id == policy.tenant_id)))
    open_plans = list(db.scalars(select(ShipmentPlan).where(ShipmentPlan.tenant_id == policy.tenant_id,
        ShipmentPlan.sku_id == sku.id, ShipmentPlan.cancelled.is_(False), ShipmentPlan.accepted_final.is_(False))))
    planned_internal = sum(p.planned_units - p.accepted_units for p in open_plans)
    own = max(0, sum(r.remaining for r in lots) - planned_internal)
    factor = confirmed_factor(offer)
    units = min(max(0, units), own // factor)
    snapshot = {**snapshot, 'lots': sorted([[r.id, r.version, r.remaining, str(r.expires_on)] for r in lots]),
                'open_plans': sorted([[p.id, p.version] for p in open_plans]), 'ship_units': units}
    reasons = state['supply_reasons']
    if not settings.origin_label or not settings.destination_label:
        reasons = reasons + ['shipment_route_missing']
    return [decision(target, 'План поставки: ' + sku.name, snapshot,
        {'quantity': units * factor, 'offer_units': units, 'origin': settings.origin_label,
         'destination': settings.destination_label, 'external_sku': offer.external_sku},
        reason=reasons[0] if reasons else 'no_action_needed' if units <= 0 else 'shipment_ready', blocked=bool(reasons))]
