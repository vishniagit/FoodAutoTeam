"""Operating workspace: setup, mapping, stock, confirmed expense imports, P&L."""
from datetime import date, timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from ..security import db_session, require
from ..models import SKU, now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplaceOffer as Offer
from ..connectors.marketplace_work import CONTRACTS
from ..connectors import ads_search
from ..connectors.ozon_readonly import FIRST_CAPTURE_REQUIRED
from ..connectors.marketplace_sales import configured
from ..services import marketplace_work as work
from ..services.audit import log
from ..services.operations import owned, claim, resolve_task
from .marketplace_reports import account_tenant

router = APIRouter(prefix='/marketplace-work', tags=['marketplace operations'])


def source_details(user, db, *, platform=False):
    account_tenant(user)
    # Reading status does not enable synchronization or make external requests.
    accounts = db.scalars(select(Account).where(Account.tenant_id == user['tenant_id'])).all()
    query = select(Stream).where(Stream.tenant_id == user['tenant_id'], Stream.account_id.in_([a.id for a in accounts]))
    streams = db.scalars(query if platform else query.where(or_(Stream.kind != 'search_queries', Stream.enabled.is_(True)))).all()
    health = {}
    if platform:
        from ..services.stream_health import project
        health = project(db, user['tenant_id'], {a.id: a for a in accounts}, streams)
    jobs = db.scalars(select(Job).where(Job.tenant_id == user['tenant_id'],
        or_(Job.kind != 'search_queries', Job.stream_id.in_([stream.id for stream in streams])))
        .order_by(Job.created_at.desc()).limit(50)).all()
    return {'accounts': [{'id': account.id, 'provider': account.provider, 'label': account.label,
        'configured': configured(account.provider) and account.account_key == work.account_key(account.provider), 'next_request_at': work.instant(account.next_request_at),
        'streams': [{'id': stream.id, 'kind': stream.kind, 'enabled': stream.enabled, 'interval_minutes': stream.interval_minutes,
            'version': stream.version, 'last_success_at': stream.last_success_at, 'error': ads_search.search_stream_error(stream.kind, stream.error),
            'next_run_at': work.instant(stream.next_run_at), 'next_request_at': work.instant(stream.next_request_at),
            'supported': (account.provider, stream.kind) in CONTRACTS,
            **({'configured': work.stream_configured(account.provider, stream.kind)} if stream.kind in ads_search.INTERVALS else {}),
            **({'limitation': (ads_search.PERFORMANCE_MISSING if stream.kind in ads_search.OZON_KINDS and
                           not work.stream_configured(account.provider, stream.kind) else None) or ads_search.search_stream_error(stream.kind, stream.error) or ('Ozon не подключён: сначала выполните успешную проверочную загрузку.' if account.provider == 'ozon' and stream.kind in FIRST_CAPTURE_REQUIRED and not stream.last_success_at else 'Контракт источника пока не подтверждён.' if (account.provider, stream.kind) not in CONTRACTS else None)}
                if not platform else health[stream.id])}
            for stream in streams if stream.account_id == account.id]} for account in accounts],
        'jobs': [work.public_job(job) for job in jobs], 'worker_required': True}


class StreamInput(BaseModel):
    version: int = Field(ge=1)
    enabled: bool
    interval_minutes: int = Field(ge=30, le=10080)


def configure(identity: str, body: StreamInput, user=Depends(require('integrations.write')), db=Depends(db_session)):
    account_tenant(user)
    stream = owned(db, Stream, identity, user['tenant_id'])
    account = owned(db, Account, stream.account_id, user['tenant_id'])
    supported = (account.provider, stream.kind) in CONTRACTS
    if body.enabled and (not supported or not work.stream_configured(account.provider, stream.kind) or account.account_key != work.account_key(account.provider)):
        from ..services.stream_health import reason
        raise HTTPException(422, reason(account.provider, stream.kind))
    if body.enabled and account.provider == 'ozon' and stream.kind in FIRST_CAPTURE_REQUIRED and (not stream.last_success_at or stream.error):
        raise HTTPException(422, 'Сначала выполните успешную проверочную загрузку этого потока. Проверьте подписку Ozon и права ключа.')
    if body.enabled and account.provider == 'ym' and stream.kind in ('sales', 'finance','funnel','payments','ads','promos','reviews','questions') and (not stream.last_success_at or stream.error):
        checked = db.scalar(select(Job).where(Job.tenant_id == user['tenant_id'], Job.stream_id == stream.id,
            Job.status == 'done').order_by(Job.updated_at.desc()).limit(1))
        if not checked or checked.result.get('coverage_scope') != 'partial':
            raise HTTPException(422, 'Сначала проверьте доступ загрузкой отчёта Яндекс Маркета. NO_DATA допускает повторную проверку раз в день.')
    if stream.kind == 'search_queries' and stream.next_request_at and work.instant(stream.next_request_at) > now():
        next_run = work.instant(stream.next_request_at)
    else:
        next_run = now()
    minimum = max(1440 if account.provider == 'ym' and stream.kind in ('funnel','payments','ads','promos','reviews','questions')
                  else work.minimum_interval(account.provider, stream.kind),
                  (work.request_interval(account.provider, stream.kind)+59)//60 if supported else 0)
    if body.interval_minutes < minimum:
        raise HTTPException(422, f'Минимальный интервал потока для подключённого ключа: {minimum} мин.')
    claim(db, stream, body.version)
    stream.enabled, stream.interval_minutes, stream.next_run_at = body.enabled, body.interval_minutes, next_run
    log(db, user, 'marketplace.stream_configured', {'stream_id': identity, **body.model_dump()})
    db.commit()
    return {'ok': True, 'version': stream.version}


class Capture(BaseModel):
    kind: Literal['orders', 'sales', 'catalog', 'stocks', 'finance', 'reviews', 'prices', 'questions', 'ads', 'funnel', 'funnel_days', 'promos', 'promo_items', 'payments',
                  'ads_zones', 'ads_clusters', 'ads_cluster_list', 'ads_cluster_bids', 'search_queries',
                  'ozon_ads_daily', 'ozon_ads_products', 'ozon_ads_campaigns']
    since: date
    until: date


def capture(identity: str, body: Capture, user=Depends(require('marketplace_reports.sync')), db=Depends(db_session)):
    account_tenant(user)
    try: work.legacy.valid_period(body.since, body.until)
    except ValueError as error: raise HTTPException(422, str(error)) from None
    if body.kind == 'orders' and body.since < work.legacy.today()-timedelta(days=89):
        raise HTTPException(422, 'Историю заказов можно загрузить за последние 90 дней.')
    if body.kind == 'funnel_days' and (body.since < work.legacy.today()-timedelta(days=7) or (body.until-body.since).days >= 7):
        raise HTTPException(422, 'Для дневной воронки WB выберите до семи последних дней.')
    account = owned(db, Account, identity, user['tenant_id'])
    if not work.stream_configured(account.provider, body.kind) or account.account_key != work.account_key(account.provider):
        raise HTTPException(422, 'Настройте доступ именно к этому кабинету, затем повторите загрузку.')
    if (account.provider, body.kind) not in CONTRACTS:
        from ..services.stream_health import reason
        raise HTTPException(422, reason(account.provider, body.kind))
    stream = db.scalar(select(Stream).where(Stream.tenant_id == user['tenant_id'], Stream.account_id == identity, Stream.kind == body.kind))
    if not stream: raise HTTPException(422, 'Сначала завершите подключение кабинета.')
    if body.kind in ads_search.INTERVALS:
        first, _ = ads_search.window(body.kind, body.until)
        if body.kind == 'search_queries' and not stream.enabled:
            raise HTTPException(422, 'Сначала включите поток поисковых запросов в Синхронизациях.')
        if body.since < first or (body.kind == 'ozon_ads_products' and body.since < work.legacy.today()-timedelta(days=1)):
            raise HTTPException(422, 'Период превышает максимальное окно источника.')
    try:
        job, _ = work.enqueue(db, stream, body.since, body.until)
        log(db, user, 'marketplace.capture_requested', {'job_id': job.id, 'kind': body.kind})
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Поток уже запускается. Обновите состояние.')
    return work.public_job(job, account.provider)


def read_offers(db, user, q='', account_id=None, offset=0, state='all', provider='all'):
    query = select(Offer, Account).join(Account, (Account.id == Offer.account_id)&(Account.tenant_id == Offer.tenant_id)).where(Offer.tenant_id == user['tenant_id'])
    if account_id: query = query.where(Offer.account_id == account_id)
    if provider != 'all': query = query.where(Account.provider == provider)
    # Linked offers can be hidden so the screen shows only what still needs a decision.
    if state == 'unlinked': query = query.where(Offer.sku_id.is_(None))
    elif state == 'linked': query = query.where(Offer.sku_id.is_not(None))
    if q:
        from sqlalchemy import or_
        query = query.where(or_(Offer.name.ilike('%'+q+'%'), Offer.article.ilike('%'+q+'%'), Offer.external_sku.ilike('%'+q+'%')))
    rows = db.execute(query.order_by(Offer.name, Offer.id).offset(offset).limit(26)).all()
    skus = {sku.id: sku for sku in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_([offer.sku_id for offer, _ in rows if offer.sku_id])))}
    return {'items': [{**{key: getattr(offer, key) for key in ('id','external_sku','article','name','barcodes','sku_id','unit_factor','packaging','version')},
        'provider': account.provider, 'account': account.label, 'sku_name': skus[offer.sku_id].name if offer.sku_id in skus else None,
        'suggestions': [{'id': sku.id, 'name': sku.name, 'code': sku.code} for sku in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.status != 'archived',
            (SKU.code == offer.article) | SKU.ean.in_(offer.barcodes)).limit(5))] if not offer.sku_id else []}
        for offer, account in rows[:25]], 'has_more': len(rows)>25}


class Mapping(BaseModel):
    version: int = Field(ge=1)
    sku_id: str
    sku_version: int = Field(ge=1)
    packaging: Literal['product', 'pack', 'multipack', 'bundle']
    unit_factor: int = Field(ge=1, le=10000)


def save_mapping(identity, body, user, db, *, commit=True, audit_context=None):
    offer = owned(db, Offer, identity, user['tenant_id']); sku = owned(db, SKU, body.sku_id, user['tenant_id'])
    if sku.version != body.sku_version or sku.status == 'archived': raise HTTPException(409, 'Карточка товара изменилась; выберите текущую версию.')
    if body.packaging == 'bundle' and body.unit_factor != 1: raise HTTPException(422, 'Состав смешанного набора задаётся в карточке комплекта; коэффициент предложения должен быть 1.')
    before = offer.sku_id
    claim(db, offer, body.version)
    offer.sku_id, offer.packaging, offer.unit_factor, offer.confirmed_by = sku.id, body.packaging, body.unit_factor, user['id']
    resolve_task(db, user['tenant_id'], 'marketplace_mapping', offer.id)
    log(db, user, 'marketplace.offer_linked', {'offer_id': identity, 'before_sku_id': before, **body.model_dump(), **(audit_context or {})})
    if commit: db.commit()
    return {'ok': True, 'version': offer.version}
