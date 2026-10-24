"""Loaded-day coverage for sales analytics; missing days are not zero sales."""
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceJob as Job
from .marketplace_work import coverage
from .marketplace_reports import today as moscow_today


class SalesCoverage:
    def __init__(self, db, tenant, since, until):
        accounts = list(db.scalars(select(Account).where(Account.tenant_id == tenant)))
        self.accounts = {a.id: a.provider for a in accounts if a.provider in ('wb', 'ozon', 'ym')}
        self.jobs = {identity: [] for identity in self.accounts}
        for job in db.scalars(select(Job).where(Job.tenant_id == tenant, Job.kind == 'sales',
                Job.status == 'done', Job.since <= until, Job.until >= since)):
            if job.account_id in self.jobs: self.jobs[job.account_id].append(job)
        self.providers = sorted(set(self.accounts.values()))

    def complete(self, provider, since, until):
        if until >= moscow_today(): return False
        identities = [key for key, value in self.accounts.items() if value == provider]
        return bool(identities) and all(coverage(self.jobs[key], since, until) for key in identities)
