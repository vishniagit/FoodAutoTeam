"""Weighted rates from the same local facts used by the new SKU calculator."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, select

from ..marketplace_work_models import MarketplaceAccount, MarketplaceFact, MarketplaceJob
from ..models import SKU
from ..report_models import FactSKUDay as Fact
from .marketplace_analytics_data import complete

from . import calc_settings
CENT = Decimal('.01')
METRICS = {
    'commission': ('revenue', Decimal('.0001'), 100),
    'logistics': ('units', CENT, 1),
    'ads': ('revenue', Decimal('.0001'), 100),
    'storage': ('units', CENT, 1),
}


def window(db, tenant, business_date):
    days = calc_settings.get(db, tenant, 'unit.facts_days')
    return business_date - timedelta(days=days), business_date - timedelta(days=1)


class Totals:
    def __init__(self):
        self.buyouts = Decimal(0)
        self.expenses = defaultdict(Decimal)
        self.bases = defaultdict(Decimal)

    def add(self, units, contributions):
        if units is not None:
            self.buyouts += units
        for field, expense, denominator in contributions:
            self.expenses[field] += expense
            if denominator is not None:
                self.bases[field] += denominator

    def rates(self, *, commission_scale=Decimal('.0001')):
        result = {}
        for field, (_, scale, multiplier) in METRICS.items():
            if field == 'commission':
                scale = commission_scale
            expense, basis = self.expenses[field], self.bases[field]
            if basis > 0 and expense >= 0:
                value = (expense * multiplier / basis).quantize(scale, rounding=ROUND_HALF_UP)
                if value <= (100 if multiplier == 100 else 1_000_000_000):
                    result[field] = value
        return result


def for_price_rates(db, tenant, provider, since, until):
    # All price rate candidates require commission AND logistics. Neither has
    # a raw-ad fallback, so an absent input rules out every candidate.
    scope = [Fact.tenant_id == tenant, Fact.grain == 'offer', Fact.day.between(since, until)]
    if provider != 'all':
        scope.append(Fact.provider == provider)
    observed = [select(Fact.id).where(*scope, getattr(Fact, field).is_not(None)).exists()
                for field in ('commission', 'logistics')]
    if not db.scalar(select(observed[0] & observed[1])):
        return {}, {}, Totals()
    return aggregate(db, tenant, provider, since, until)


def aggregate(db, tenant, provider, since, until, *, category=None, include_ads=True):
    """Load one provider and window, returning totals per SKU, category and provider."""
    query = select(Fact.sku_id, Fact.account_id, Fact.offer, Fact.day, Fact.complete_mask,
        Fact.completeness, Fact.units, Fact.returns, Fact.revenue, Fact.commission,
        Fact.logistics, Fact.ads, Fact.storage, SKU.category).outerjoin(
        SKU, (SKU.id == Fact.sku_id) & (SKU.tenant_id == tenant),
    ).where(Fact.tenant_id == tenant, Fact.grain == 'offer', Fact.day.between(since, until))
    if provider != 'all':
        query = query.where(Fact.provider == provider)
    if category is not None:
        query = query.where(SKU.category == category)

    ad_spend, shared, ad_windows = {}, set(), defaultdict(list)
    if include_ads:
        raw = MarketplaceFact
        ads = select(raw.account_id, raw.external_sku, raw.day, func.sum(func.abs(raw.amount))).join(
            MarketplaceAccount, (MarketplaceAccount.id == raw.account_id) & (MarketplaceAccount.tenant_id == tenant),
        ).where(raw.tenant_id == tenant, raw.kind == 'ads', raw.external_sku != '',
                raw.day.between(since, until), raw.amount.is_not(None))
        expenses = select(Fact.account_id).where(Fact.tenant_id == tenant,
            Fact.grain == 'provider', Fact.day.between(since, until), Fact.ads != 0)
        jobs = select(MarketplaceJob.account_id, MarketplaceJob.since, MarketplaceJob.until).join(
            MarketplaceAccount, (MarketplaceAccount.id == MarketplaceJob.account_id) & (MarketplaceAccount.tenant_id == tenant),
        ).where(MarketplaceJob.tenant_id == tenant, MarketplaceJob.kind == 'ads', MarketplaceJob.status == 'done',
                MarketplaceJob.since <= until, MarketplaceJob.until >= since)
        if provider != 'all':
            jobs = jobs.where(MarketplaceAccount.provider == provider)
            ads = ads.where(MarketplaceAccount.provider == provider)
            expenses = expenses.where(Fact.provider == provider)
        ad_spend = {(account, offer, day): amount for account, offer, day, amount in db.execute(
            ads.group_by(raw.account_id, raw.external_sku, raw.day))}
        shared = set(db.scalars(expenses.distinct()))
        for account, start, end in db.execute(jobs.distinct()):
            ad_windows[account].append((start, end))

    skus, categories, total = defaultdict(Totals), defaultdict(Totals), Totals()
    offers = {}
    for row in db.execute(query.execution_options(yield_per=1000)):
        spend = ad_spend.pop((row.account_id, row.offer, row.day), None)
        bucket = skus[row.sku_id], categories[row.category], total
        offers[row.account_id, row.offer] = bucket
        units = row.units - (row.returns if complete(row, 'returns') else 0) if complete(row, 'units') else None
        revenue = row.revenue if complete(row, 'revenue') else None
        contributions = []
        for field, (basis, _, _) in METRICS.items():
            expense = getattr(row, field) if complete(row, field) else None
            if field == 'ads' and not expense:
                # The same expenditure can appear in Finance and Ads. Use the
                # SKU charge first and use campaign spend only where it is absent.
                if spend is not None:
                    expense = spend
                elif any(start <= row.day <= end for start, end in ad_windows.get(row.account_id, ())):
                    expense = Decimal(0)
                elif row.account_id in shared:
                    expense = None
            if expense is not None:
                contributions.append((field, expense, revenue if basis == 'revenue' else units))
        for group in bucket:
            group.add(units, contributions)
    # Campaign-only days still contribute spend for an offer that sold in the
    # window. There is no basis to allocate unlinked/account-wide expenses.
    for (account, offer, _), spend in ad_spend.items():
        for group in offers.get((account, offer), ()):
            group.expenses['ads'] += spend
    return skus, categories, total
