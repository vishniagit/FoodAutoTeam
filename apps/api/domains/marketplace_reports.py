"""Authenticated, tenant-bound sales reports and CSV downloads."""
import os
from collections import defaultdict
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..security import db_session, require
from ..services import marketplace_reports as reports
from ..services.audit import log
from ..services import marketplace_work as work
from ..marketplace_work_models import MarketplaceStream as Stream
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

router = APIRouter(prefix='/marketplace-reports', tags=['marketplace sales reports'])


def account_tenant(user):
    # A server-wide env file describes one account, never all organizations.
    tenant = os.getenv('MARKETPLACE_TENANT_ID', 'demo' if os.getenv('DEMO_MODE') == 'true' else '')
    if not tenant or user['tenant_id'] != tenant:
        raise HTTPException(403, 'API-ключи не привязаны к вашей организации.')


def period(since, until):
    try:
        reports.valid_period(since, until)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


def linked(db, tenant, result):
    """Product rows get the id of our product when the marketplace offer is linked to one."""
    from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    primary = {a.provider: a.id for a in accounts.values() if a.account_key == work.account_key(a.provider)}
    links = defaultdict(set)
    for offer in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.account_id.in_(accounts))):
        provider = accounts[offer.account_id].provider
        if provider not in primary or primary[provider] == offer.account_id:
            links[provider, offer.external_sku].add(offer.sku_id)
    unique = {key: next(iter(ids)) for key, ids in links.items() if len(ids) == 1}
    sources = []
    for source in result['sources']:
        if report := source.get('report'):
            rows = [dict(row, product_id=unique.get((source['provider'], str(row.get('sku')))))
                    for row in report.get('products', [])]
            source = {**source, 'report': {**report, 'products': rows}}
        sources.append(source)
    return {**result, 'sources': sources}


class SyncRequest(BaseModel):
    since: date
    until: date
    provider: Literal['wb', 'ozon', 'ym', 'both', 'all'] = 'both'


def sync(body: SyncRequest, user=Depends(require('marketplace_reports.sync')), db=Depends(db_session)):
    account_tenant(user)
    period(body.since, body.until)
    providers = list(reports.OPERATING_PROVIDERS if body.provider == 'all' else reports.PROVIDERS) if body.provider in ('both', 'all') else [body.provider]
    if body.provider == 'ym' and not reports.configured('ym'):
        raise HTTPException(422, 'Укажите YANDEX_API_TOKEN и YANDEX_BUSINESS_ID в серверных настройках.')
    try:
        accounts = work.ensure_accounts(db, user['tenant_id'])
        ids = []
        for account in accounts:
            if account.provider not in providers: continue
            if body.provider == 'all' and not reports.configured(account.provider): continue
            stream = db.scalar(select(Stream).where(Stream.tenant_id == user['tenant_id'], Stream.account_id == account.id, Stream.kind == 'sales'))
            job, _ = work.enqueue(db, stream, body.since, body.until)
            ids.append(job.id)
        log(db, user, 'marketplace_report.sync_requested', {'since': str(body.since), 'until': str(body.until), 'providers': providers})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Поток уже запускается. Обновите состояние и повторите.')
    if not ids: raise HTTPException(422, 'Нет настроенных кабинетов для загрузки.')
    return work.grouped_job(db, user['tenant_id'], '~'.join(ids))


def job_status(job_id: str, user=Depends(require('marketplace_reports.read')), db=Depends(db_session)):
    account_tenant(user)
    job = work.grouped_job(db, user['tenant_id'], job_id)
    if not job:
        raise HTTPException(404, 'Загрузка не найдена в вашей организации.')
    return job
