"""Cumulative 30/60/90-day evidence. A changed source creates a new snapshot."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import and_, select

from ..committee_launch_models import LaunchMilestone, LaunchPlan, LaunchReview
from ..marketplace_analytics_models import MarketplaceStockDay
from ..models import Notification, SKU, now
from ..marketplace_work_models import MarketplaceAccount, MarketplaceOffer
from ..report_models import BITS, FactSKUDay
from ..security import effective_roles, permissions
from .audit import log
from .committee_common import denied, invalid, rows, staff
from .operations import money
from .sku_launch import digest
from . import committee_launch as launch

METRICS = {'units': 'units', 'revenue': 'revenue', 'margin': 'profit_known'}


def decision_forecast(material):
    forecast = material.get('forecast', {})
    projections = forecast.get('projections', {})
    manual = material.get('market_review', {}).get('planned_units', {})
    result = {}
    for scenario in material.get('scenarios', []):
        if scenario['scenario'] != 'base':
            continue
        channel = scenario['channel']
        for days in (30, 60, 90):
            key = f'{channel}:{days}'
            values = projections.get(key)
            units = manual.get(key, values[1] if values else None)
            revenue = money(Decimal(scenario['seller_revenue']) * units) if units is not None else None
            margin = money((Decimal(scenario['margin_rub']) + Decimal(scenario.get('tax', '0'))) * units) if units is not None else None
            result[key] = {'units': str(units) if units is not None else None,
                           'revenue': str(revenue) if revenue is not None else None,
                           'margin': str(margin) if margin is not None else None}
    return result


def stock_days(db, plan, sku_id, channel, end, per_day):
    stock = MarketplaceStockDay
    if not per_day or per_day <= 0:
        return None
    quantities = list(db.scalars(select(stock.stock_end).where(stock.tenant_id == plan.tenant_id, stock.sku_id == sku_id,
        stock.provider == channel, stock.day == end)))
    if not quantities or any(value is None for value in quantities):
        return None
    return str(money(sum(quantities) / per_day))


def metric_is_complete(row, metric):
    return bool(row.complete_mask & BITS[metric]) and getattr(row, metric) is not None


def data_accounts(db, plan, sku_id):
    query = (select(MarketplaceAccount.provider, MarketplaceAccount.id)
             .join(MarketplaceOffer, and_(MarketplaceOffer.account_id == MarketplaceAccount.id,
                                         MarketplaceOffer.tenant_id == MarketplaceAccount.tenant_id))
             .where(MarketplaceAccount.tenant_id == plan.tenant_id, MarketplaceOffer.sku_id == sku_id))
    accounts = defaultdict(set)
    for channel, account_id in db.execute(query):
        accounts[channel].add(account_id)
    return accounts


def totals(entries, guards, accounts, days):
    missing, values = {}, {}
    for key, metric in METRICS.items():
        known = []
        for day in set(entries) | set(guards):
            daily = entries.get(day, [])
            by_account = guards.get(day, {})
            if any(not metric_is_complete(row, metric) for row in daily):
                continue
            if accounts:
                if any(account not in by_account or not metric_is_complete(by_account[account], metric) or
                       getattr(by_account[account], metric) != 0 for account in accounts):
                    continue
            elif not daily:
                continue
            known.append(sum((getattr(row, metric) for row in daily), Decimal(0)))
        missing[key] = days - len(known)
        values[key] = None if not known else format(sum(known), 'f') if key == 'units' else str(money(sum(known)))
    return values, missing


def source_key(row):
    return [row.provider, row.account_id, row.offer, str(row.day), row.complete_mask,
            [str(getattr(row, value)) for value in METRICS.values()], row.source]


def evidence(db, plan, days):
    start = plan.launched_on
    end = start + timedelta(days=days - 1)
    request = launch.launch_request(db, plan)
    sku_id = request.sku_id if request else None
    product = db.scalar(rows(SKU, plan.tenant_id).where(SKU.id == sku_id)) if sku_id else None
    fact = FactSKUDay
    window = rows(fact, plan.tenant_id).where(fact.day.between(start, end))
    records = list(db.scalars(window.where(fact.sku_id == sku_id, fact.grain == 'offer'))) if product else []
    mapped = data_accounts(db, plan, sku_id) if product else {}
    expected = {key.split(':', 1)[0] for key in plan.forecast if key.endswith(f':{days}')}
    channels = expected | {r.provider for r in records} | mapped.keys()
    if not channels:
        channels = {'unspecified'}
    provider_rows = list(db.scalars(window.where(fact.provider.in_(channels), fact.grain == 'provider'))) if product else []
    category_rows = list(db.scalars(window.join(SKU, and_(SKU.id == fact.sku_id, SKU.tenant_id == fact.tenant_id)).where(
        SKU.category == product.category, fact.provider.in_(channels), fact.grain == 'offer'))) if product and product.category else []
    data = []
    for channel in sorted(channels):
        per_day, guards, category = defaultdict(list), defaultdict(dict), defaultdict(list)
        for record in records:
            if record.provider == channel:
                per_day[record.day].append(record)
        for row in provider_rows:
            if row.provider == channel:
                guards[row.day][row.account_id] = row
        for row in category_rows:
            if row.provider == channel:
                category[row.day].append(row)
        accounts = set(mapped.get(channel, ())) | {r.account_id for r in records if r.provider == channel and guards}
        values, coverage = totals(per_day, guards, accounts, days)
        category_accounts = {r.account_id for rows_for_day in category.values() for r in rows_for_day} | accounts
        category_fact, category_coverage = totals(category, guards, category_accounts if guards else set(), days)
        category_margin = category_fact['margin']
        share = None
        if values['margin'] is not None and category_margin is not None and Decimal(category_margin) > 0 and not (
                coverage['margin'] or category_coverage['margin']):
            share = str(money(Decimal(values['margin']) / Decimal(category_margin) * 100))
        daily_units = Decimal(values['units']) / days if values['units'] is not None and coverage['units'] == 0 else None
        data.append({'channel': channel, 'plan': plan.forecast.get(f'{channel}:{days}', {}),
            'fact': values, 'missing_days': coverage, 'days_of_stock': stock_days(db, plan, sku_id, channel, end, daily_units),
            'category_margin': category_margin, 'category_missing_days': category_coverage['margin'], 'category_share_pct': share})
    lines, _, _, budget_basis = launch.budget(db, plan, through=end)
    basis = sorted((source_key(row) for row in [*records, *provider_rows, *category_rows]), key=lambda key: key[:4])
    return {'start': str(start), 'end': str(end), 'channels': data, 'budget': lines, 'budget_basis': budget_basis,
            'facts_fingerprint': digest(basis)}


def allowed(user):
    return bool(effective_roles(user) & {'product_manager', 'finance', 'head', 'admin'} and
                permissions(user) & {'ideas.write', 'committee.finance_review'})


def capture(db, user, plan, days, *, decision=None, note=None, automated=False):
    if not plan.launched_on or launch.local_today(db, plan.tenant_id) < plan.launched_on + timedelta(days=days):
        invalid('Период оценки ещё не наступил')
    if not automated and not allowed(user):
        denied('Сверку проводят продакт-менеджер и финансы')
    source = evidence(db, plan, days)
    snapshot = {**source, 'decision': decision, 'note': note if decision else None}
    key = digest(snapshot)
    existing = db.scalar(rows(LaunchReview, plan.tenant_id).where(LaunchReview.plan_id == plan.id,
                                                                 LaunchReview.days == days, LaunchReview.fingerprint == key))
    if existing:
        return existing
    record = LaunchReview(tenant_id=plan.tenant_id, plan_id=plan.id, days=days, fingerprint=key,
                          snapshot=snapshot, author=user['id'])
    db.add(record)
    db.flush()
    if decision:
        for notice in db.scalars(rows(Notification, plan.tenant_id).where(
                Notification.kind == 'committee.launch_review_due',
                Notification.object_ref == f'{plan.id}:review_{days}', Notification.resolved_at.is_(None))):
            notice.resolved_at = now()
        launch.set_milestone(db, user, plan, f'review_{days}', status='done')
    else:
        notify_due(db, plan, days)
    log(db, user, 'committee.launch_review', {'id': record.id, 'plan_id': plan.id, 'days': days, 'decision': decision,
                                              'fingerprint': key})
    return record


def reviews(db, plan, financial):
    query = rows(LaunchReview, plan.tenant_id).where(LaunchReview.plan_id == plan.id)
    result = []
    for row in db.scalars(query.order_by(LaunchReview.days, LaunchReview.created_at.desc(), LaunchReview.id)):
        snapshot = row.snapshot
        channels = snapshot['channels']
        budget = snapshot['budget']
        if not financial:
            budget = []
            channels = [{**entry, 'plan': {'units': entry['plan'].get('units')},
                         'fact': {'units': entry['fact'].get('units')},
                         'category_margin': None, 'category_missing_days': None, 'category_share_pct': None,
                         'missing_days': {'units': entry['missing_days']['units']}} for entry in channels]
        result.append({'id': row.id, 'days': row.days, 'author': row.author, 'captured_at': row.created_at,
                       'start': snapshot['start'], 'end': snapshot['end'], 'channels': channels, 'budget': budget,
                       'decision': snapshot.get('decision'), 'note': snapshot.get('note') if financial else None})
    return result


def notify_due(db, plan, days):
    tenant = plan.tenant_id
    milestone = db.scalar(rows(LaunchMilestone, tenant).where(
        LaunchMilestone.plan_id == plan.id, LaunchMilestone.kind == f'review_{days}'))
    if not milestone or milestone.status == 'done':
        return
    person = staff(db, tenant).get(milestone.assignee_id)
    if not person:
        return
    identity = f'{plan.id}:review_{days}'
    role = 'committee:' + digest(person.subject)[:32]
    kind = 'committee.launch_review_due'
    if not db.scalar(rows(Notification, tenant).where(
            Notification.kind == kind, Notification.object_ref == identity, Notification.role == role)):
        db.add(Notification(tenant_id=tenant, kind=kind, object_ref=identity, role=role,
                            subject=person.subject, title=f'Наступил срок сверки запуска · {days} дней'))


def auto_capture(db, user, today):
    tenant = user['tenant_id']
    for days in (30, 60, 90):
        existing = rows(LaunchReview, tenant).where(LaunchReview.plan_id == LaunchPlan.id, LaunchReview.days == days)
        query = rows(LaunchPlan, tenant).where(LaunchPlan.launched_on <= today - timedelta(days=days),
                                              ~existing.exists())
        for plan in db.scalars(query.order_by(LaunchPlan.launched_on).limit(25).with_for_update(skip_locked=True)):
            capture(db, user, plan, days, automated=True)
