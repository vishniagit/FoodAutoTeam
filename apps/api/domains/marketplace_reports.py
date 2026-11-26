"""Authenticated, tenant-bound sales reports and CSV downloads."""
import csv
import io
import os
from collections import defaultdict
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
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


@router.get('')
def read(since: date, until: date, user=Depends(require('marketplace_reports.read')), db=Depends(db_session)):
    account_tenant(user)
    period(since, until)
    result = linked(db, user['tenant_id'], work.read_reports(db, user['tenant_id'], since, until))
    log(db, user, 'marketplace_report.read', {'since': str(since), 'until': str(until)})
    db.commit()
    return result


@router.get('/latest')
def latest(user=Depends(require('marketplace_reports.read')), db=Depends(db_session)):
    account_tenant(user)
    saved = work.latest_period(db, user['tenant_id'])
    if saved is None:
        return None
    log(db, user, 'marketplace_report.read', saved)
    db.commit()
    return linked(db, user['tenant_id'], work.read_reports(db, user['tenant_id'], date.fromisoformat(saved['since']), date.fromisoformat(saved['until'])))


class SyncRequest(BaseModel):
    since: date
    until: date
    provider: Literal['wb', 'ozon', 'ym', 'both', 'all'] = 'both'


@router.post('/sync', status_code=202)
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


@router.get('/jobs/{job_id}')
def job_status(job_id: str, user=Depends(require('marketplace_reports.read')), db=Depends(db_session)):
    account_tenant(user)
    job = work.grouped_job(db, user['tenant_id'], job_id)
    if not job:
        raise HTTPException(404, 'Загрузка не найдена в вашей организации.')
    return job


@router.get('/csv')
def export(since: date, until: date, provider: Literal['wb', 'ozon', 'ym'], user=Depends(require('marketplace_reports.read')), db=Depends(db_session)):
    account_tenant(user)
    period(since, until)
    report = next((source['report'] for source in work.read_reports(db, user['tenant_id'], since, until)['sources'] if source['provider'] == provider), None)
    if report is None:
        raise HTTPException(404, 'Сначала загрузите отчёт за выбранный период.')
    output = io.StringIO()
    writer = csv.writer(output, delimiter=';')
    writer.writerow(['Площадка', 'SKU', 'Артикул', 'Товар', 'Продано, шт.', 'Возвращено, шт.', 'Продажи, руб.', 'Возвраты, руб.', 'За вычетом возвратов, руб.', 'Период с', 'Период по', 'Обновлено'])
    for row in report['products']:
        # External labels must not become spreadsheet formulas.
        def safe(value):
            text = str(value)
            return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) else text
        writer.writerow([provider.upper(), safe(row['sku']), safe(row['article']), safe(row['name']), row['sales_quantity'], row['returns_quantity'], row['sales_amount'], row['returns_amount'], row['net_amount'], str(since), str(until), report['updated_at']])
    log(db, user, 'marketplace_report.exported', {'provider': provider, 'since': str(since), 'until': str(until)})
    db.commit()
    return Response(('\ufeff' + output.getvalue()).encode('utf-8'), media_type='text/csv; charset=utf-8', headers={
        'Content-Disposition': f'attachment; filename="sales-{provider}-{since}-{until}.csv"'})
