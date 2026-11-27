"""Operating workspace: setup, mapping, stock, confirmed expense imports, P&L."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from ..security import actor, db_session, require, permissions
from ..models import SKU, now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceExpenseImport as ExpenseImport
from ..connectors.marketplace_work import CONTRACTS
from ..connectors import ads_search
from ..connectors.ozon_readonly import FIRST_CAPTURE_REQUIRED
from ..connectors.marketplace_sales import configured
from ..services import marketplace_work as work
from ..services.audit import log
from ..services.operations import owned, claim, resolve_task
from .marketplace_reports import account_tenant

router = APIRouter(prefix='/marketplace-work', tags=['marketplace operations'])


@router.get('/analytics')
def analytics(kind: Literal['orders','sales','finance','stocks','prices','quality','funnel','payments','ads','promos','reviews','questions'],
              since: date | None = None, until: date | None = None,
              provider: Literal['all','wb','ozon','ym'] = 'all',
              campaign: str | None = Query(None, max_length=120), model: Literal['FBS','FBY'] | None = None,
              warehouse: str | None = Query(None, max_length=200),
              aggregation: Literal['WEEK','MONTH'] = 'WEEK',
              user=Depends(actor), db=Depends(db_session)):
    account_tenant(user)
    needed = 'finance.read' if kind in ('finance', 'payments') else 'catalog.read' if kind in ('stocks', 'quality') else 'reviews.read' if kind in ('reviews', 'questions') else 'sales.read' if kind in ('prices','funnel','ads','promos') else 'marketplace_reports.read'
    if needed not in permissions(user): raise HTTPException(403, 'Нет доступа к данным раздела.')
    if kind in ('funnel','payments','ads','promos','reviews','questions') and provider not in ('all','ym'):
        raise HTTPException(422, 'Этот формат отчёта относится к Яндекс Маркету; для WB/Ozon используйте существующие аналитические API раздела.')
    if (campaign or model or warehouse) and provider != 'ym':
        raise HTTPException(422, 'Для детализации магазина, модели и склада выберите Яндекс Маркет.')
    if (campaign and kind not in ('orders', 'sales')) or (model and kind not in ('orders','sales','stocks')) or (warehouse and kind != 'stocks'):
        raise HTTPException(422, 'Источник не допускает выбранную детализацию.')
    from ..services.workspace_v2 import period
    from ..services.marketplace_analytics import report
    start, end = period(since, until)
    checked_period(start, end)
    return report(db, user, kind, start, end, provider, campaign=campaign, model=model, warehouse=warehouse, aggregation=aggregation)


@router.get('/yandex/overview')
def yandex_overview(user=Depends(require('marketplace_reports.read')), db=Depends(db_session)):
    account_tenant(user)
    from ..services.yandex_market import overview
    return overview(db, user)


@router.post('/yandex/check')
def yandex_check(user=Depends(require('integrations.write'))):
    account_tenant(user)
    import asyncio
    from ..connectors.yandex_market import verify_connection
    from ..connectors.http import ConnectorError
    try:
        return {'provider': 'ym', 'read_only': True, **asyncio.run(verify_connection())}
    except ConnectorError as error:
        raise HTTPException(422, 'Не удалось проверить Яндекс Маркет: '+str(error.code)) from None


def checked_period(since, until):
    if since > until or (until-since).days > 365 or until > work.legacy.today():
        raise HTTPException(422, 'Укажите период до 366 дней, без будущих дат.')


@router.get('/sources')
def sources(user=Depends(require('integrations.read')), db=Depends(db_session)):
    return source_details(user, db)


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


@router.post('/setup')
def setup(user=Depends(require('integrations.write')), db=Depends(db_session)):
    account_tenant(user)
    try:
        work.ensure_accounts(db, user['tenant_id'])
        log(db, user, 'marketplace.setup', {})
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Настройка уже выполняется. Обновите состояние.')
    return sources(user, db)


class StreamInput(BaseModel):
    version: int = Field(ge=1)
    enabled: bool
    interval_minutes: int = Field(ge=30, le=10080)


@router.put('/streams/{identity}')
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


@router.post('/accounts/{identity}/capture', status_code=202)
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


@router.get('/offers')
def offers(q: str = Query('', max_length=120), account_id: str | None = None, offset: int = Query(0, ge=0, le=100000),
           user=Depends(require('catalog.read')), db=Depends(db_session)):
    account_tenant(user)
    return read_offers(db, user, q, account_id, offset)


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


@router.put('/offers/{identity}/mapping')
def mapping(identity: str, body: Mapping, user=Depends(require('catalog.write')), db=Depends(db_session)):
    account_tenant(user)
    return save_mapping(identity, body, user, db)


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


@router.get('/stocks')
def stocks(account_id: str | None = None, q: str = Query('', max_length=120), offset: int = Query(0, ge=0, le=100000),
           status: str = Query('available', min_length=1, max_length=80, pattern=r'^[a-zA-Z_]+$'),
           user=Depends(require('catalog.read')), db=Depends(db_session)):
    account_tenant(user)
    return work.stock_report(db, user['tenant_id'], account_id, q, offset, status=status)


@router.get('/facts/{identity}')
def fact(identity: str, user=Depends(actor), db=Depends(db_session)):
    account_tenant(user)
    row = owned(db, Fact, identity, user['tenant_id'])
    needed = 'catalog.read' if row.kind == 'stocks' else 'finance.read' if row.kind in ('finance','payments') else 'reviews.read' if row.kind in ('reviews', 'questions') else 'sales.read' if row.kind in ('ads', 'funnel', 'promos','prices','price_benchmarks') else 'marketplace_reports.read'
    if row.kind in ads_search.OZON_KINDS | {'ads_zones', 'ads_cluster_bids'}:
        needed = 'finance.read'
    if needed not in permissions(user): raise HTTPException(403, 'Нет доступа к исходной операции.')
    return {key: getattr(row, key) for key in ('id','source_id','account_id','kind','external_sku','day','category','amount','quantity','raw','revision','job_id','updated_at')}


@router.get('/profit')
def profit(since: date, until: date, account_id: str | None = None,
           user=Depends(require('finance.read')), db=Depends(db_session)):
    account_tenant(user); checked_period(since, until)
    return work.profit_report(db, user['tenant_id'], since, until, account_id)


@router.get('/operations')
def operations(since: date, until: date, kind: Literal['orders', 'sales','finance'] = 'sales', account_id: str | None = None,
               sku_id: str | None = None, offset: int = Query(0, ge=0, le=100000),
               user=Depends(require('finance.read')), db=Depends(db_session)):
    account_tenant(user); checked_period(since, until)
    query = select(Fact).where(Fact.tenant_id == user['tenant_id'], Fact.kind == kind, Fact.day >= since, Fact.day <= until)
    if account_id: query = query.where(Fact.account_id == account_id)
    if sku_id:
        query = query.join(Offer, (Offer.tenant_id == Fact.tenant_id)&(Offer.account_id == Fact.account_id)&(Offer.external_sku == Fact.external_sku)).where(Offer.sku_id == sku_id)
    rows = db.scalars(query.order_by(Fact.day.desc(), Fact.id).offset(offset).limit(26)).all()
    return {'items': [{key: getattr(row, key) for key in ('id','source_id','day','external_sku','category','amount','quantity','revision')} for row in rows[:25]], 'has_more': len(rows)>25}


class ExpenseRow(BaseModel):
    source_id: str = Field(min_length=1, max_length=120)
    day: date
    category: Literal['cost','commission','logistics','storage','ads','other','overhead','tax']
    amount: Decimal = Field(max_digits=18, decimal_places=2)
    sku_id: str | None = None
    correction_note: str = Field(default='', max_length=500)


class ImportInput(BaseModel):
    source_key: str = Field(min_length=1, max_length=120)
    source_note: str = Field(min_length=3, max_length=2000)
    since: date
    until: date
    account_id: str | None = None
    control_total: Decimal = Field(max_digits=18, decimal_places=2)
    complete_components: list[Literal['cost','commission','logistics','storage','ads','other','overhead','tax']] = Field(default_factory=list, max_length=8)
    sales_control_total: Decimal | None = Field(default=None, max_digits=18, decimal_places=2)
    rows: list[ExpenseRow] = Field(max_length=10000)

    @model_validator(mode='after')
    def validated(self):
        if self.since > self.until: raise ValueError('Начало периода позже конца.')
        if len({row.source_id for row in self.rows}) != len(self.rows): raise ValueError('Повторные идентификаторы операций.')
        if sum((row.amount for row in self.rows), Decimal(0)) != self.control_total: raise ValueError('Контрольная сумма не совпадает с суммой строк.')
        for row in self.rows:
            if not self.since <= row.day <= self.until: raise ValueError('Операция вне указанного периода.')
            if row.amount < 0 and not row.correction_note.strip(): raise ValueError('Для возврата расхода укажите основание корректировки.')
            if row.category in ('overhead','tax') and row.sku_id: raise ValueError('Общие расходы и налоги учитываются отдельно от SKU.')
        if self.account_id and set(self.complete_components)&{'overhead','tax'}: raise ValueError('Общие расходы и налоги подтверждаются для организации.')
        if not self.account_id and set(self.complete_components)-{'overhead','tax'}: raise ValueError('Затраты товара подтверждаются для конкретного кабинета.')
        return self


@router.post('/expense-imports/preview', status_code=201)
def preview(body: ImportInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    account_tenant(user); checked_period(body.since, body.until)
    if body.account_id: owned(db, Account, body.account_id, user['tenant_id'])
    for sku_id in {row.sku_id for row in body.rows if row.sku_id}: owned(db, SKU, sku_id, user['tenant_id'])
    payload = body.model_dump(mode='json'); fingerprint = work.digest(payload)
    existing = db.scalar(select(ExpenseImport).where(ExpenseImport.tenant_id == user['tenant_id'], ExpenseImport.source_key == body.source_key))
    if existing:
        if existing.payload_hash != fingerprint: raise HTTPException(409, 'Источник уже импортирован с другим содержимым. Для корректировки нужен отдельный документ.')
        return {'id': existing.id, 'version': existing.version, 'status': existing.status, 'payload': existing.payload}
    row = ExpenseImport(tenant_id=user['tenant_id'], source_key=body.source_key, source_note=body.source_note,
        since=body.since, until=body.until, payload=payload, payload_hash=fingerprint)
    db.add(row); log(db, user, 'marketplace.expenses_previewed', {'source': body.source_key, 'rows': len(body.rows)})
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Этот источник уже импортируется. Повторите запрос.')
    return {'id': row.id, 'version': row.version, 'status': row.status, 'payload': payload}


class Confirmation(BaseModel):
    version: int = Field(ge=1)


@router.post('/expense-imports/{identity}/confirm')
def confirm(identity: str, body: Confirmation, user=Depends(require('finance.write')), db=Depends(db_session)):
    account_tenant(user)
    row = owned(db, ExpenseImport, identity, user['tenant_id'])
    if row.status == 'confirmed' and body.version == row.version-1: return {'ok': True, 'version': row.version, 'replayed': True}
    if row.status != 'draft': raise HTTPException(409, 'Импорт уже подтверждён.')
    # Serialize confirmations by tenant/account, also on SQLite, to prevent
    # concurrent drafts from inserting the same original operation twice.
    accounts = db.scalars(select(Account).where(Account.tenant_id == user['tenant_id']).order_by(Account.id).with_for_update()).all()
    if accounts: db.execute(update(Account).where(Account.tenant_id == user['tenant_id']).values(updated_at=now()))
    other = db.scalars(select(ExpenseImport).where(ExpenseImport.tenant_id == user['tenant_id'], ExpenseImport.status == 'confirmed')).all()
    original_ids = {item['source_id'] for item in row.payload['rows']}
    for previous in other:
        if previous.payload.get('account_id') != row.payload.get('account_id'): continue
        if original_ids & {item['source_id'] for item in previous.payload['rows']}: raise HTTPException(409, 'Одна из исходных операций уже подтверждена в другом импорте.')
        if previous.since <= row.until and previous.until >= row.since and set(previous.payload.get('complete_components', [])) & set(row.payload.get('complete_components', [])):
            raise HTTPException(409, 'Полнота этих статей уже подтверждена за пересекающийся период.')
    if row.payload.get('sales_control_total') is not None:
        query = select(Fact).where(Fact.tenant_id == user['tenant_id'], Fact.kind == 'sales', Fact.day >= row.since, Fact.day <= row.until)
        if row.payload.get('account_id'): query = query.where(Fact.account_id == row.payload['account_id'])
        facts = db.scalars(query.order_by(Fact.id)).all()
        if sum((fact.amount for fact in facts), Decimal(0)) != Decimal(row.payload['sales_control_total']): raise HTTPException(409, 'Выручка изменилась или не совпадает с контрольной суммой. Сначала выполните сверку.')
        row.payload = {**row.payload, 'sales_fingerprint': work.digest([[fact.id, fact.payload_hash] for fact in facts])}
    claim(db, row, body.version)
    row.status, row.confirmed_by, row.confirmed_at = 'confirmed', user['id'], now()
    log(db, user, 'marketplace.expenses_confirmed', {'id': row.id, 'version': row.version, 'total': row.payload['control_total']})
    db.commit(); return {'ok': True, 'version': row.version}


@router.get('/expense-imports')
def imports(user=Depends(require('finance.read')), db=Depends(db_session)):
    account_tenant(user)
    rows = db.scalars(select(ExpenseImport).where(ExpenseImport.tenant_id == user['tenant_id']).order_by(ExpenseImport.created_at.desc()).limit(50)).all()
    return [{key: getattr(row, key) for key in ('id','source_key','source_note','since','until','status','version','payload','confirmed_at','confirmed_by')} for row in rows]


@router.get('/expense-imports/page')
def expense_page(since: date, until: date, account_id: str | None = None, offset: int = Query(0, ge=0, le=100000),
                 user=Depends(require('finance.read')), db=Depends(db_session)):
    account_tenant(user); checked_period(since, until)
    query = select(ExpenseImport).where(ExpenseImport.tenant_id == user['tenant_id'], ExpenseImport.status == 'confirmed',
        ExpenseImport.since <= until, ExpenseImport.until >= since)
    if account_id: query = query.where(ExpenseImport.payload['account_id'].as_string() == account_id)
    batches = db.scalars(query.order_by(ExpenseImport.created_at.desc(), ExpenseImport.id).offset(offset).limit(26)).all()
    rows = batches[:25]
    items = []
    for row in rows:
        payload = {**row.payload, 'rows': [item for item in row.payload['rows'] if str(since) <= item['day'] <= str(until)]}
        items.append({**{key: getattr(row, key) for key in ('id','source_note','since','until','status','version','confirmed_at','confirmed_by')},
            'payload': payload, 'period_total': format(sum((Decimal(item['amount']) for item in payload['rows']), Decimal(0)), '.2f')})
    return {'items': items, 'has_more': len(batches)>25}


class CsvImport(BaseModel):
    csv_text: str = Field(min_length=1, max_length=1000000)
    source_note: str = Field(min_length=3, max_length=2000)
    since: date
    until: date
    account_id: str | None = None
    complete_components: list[Literal['cost','commission','logistics','storage','ads','other','overhead','tax']] = Field(default_factory=list, max_length=8)
    control_total: Decimal = Field(max_digits=18, decimal_places=2)
    sales_control_total: Decimal | None = Field(default=None, max_digits=18, decimal_places=2)


@router.post('/expense-imports/csv-preview', status_code=201)
def csv_preview(body: CsvImport, user=Depends(require('finance.write')), db=Depends(db_session)):
    import csv
    import io
    from pydantic import ValidationError
    account_tenant(user)
    source = io.StringIO(body.csv_text.lstrip('\ufeff'))
    reader = csv.DictReader(source, delimiter=';')
    if not reader.fieldnames or not {'source_id','day','category','amount'} <= set(reader.fieldnames):
        raise HTTPException(422, 'CSV должен содержать source_id;day;category;amount. Дополнительно: sku_code;correction_note.')
    raw_rows = []
    for number, row in enumerate(reader, start=2):
        if number > 10001: raise HTTPException(422, 'Не более 10 000 операций в файле.')
        if None in row: raise HTTPException(422, f'Строка {number}: лишние колонки; используйте CSV с разделителем «;».')
        sku_id = None
        if row.get('sku_code'):
            sku = db.scalar(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.code == row['sku_code']))
            if not sku: raise HTTPException(422, f'Строка {number}: товар с артикулом {row["sku_code"][:120]} не найден.')
            sku_id = sku.id
        try:
            raw_rows.append(ExpenseRow(source_id=row.get('source_id',''), day=row.get('day',''), category=row.get('category',''),
                amount=(row.get('amount') or '').replace(',','.'), sku_id=sku_id, correction_note=row.get('correction_note') or ''))
        except ValidationError:
            raise HTTPException(422, f'Строка {number}: проверьте дату YYYY-MM-DD, статью, сумму и идентификатор исходной операции.') from None
    try:
        value = ImportInput(**body.model_dump(exclude={'csv_text'}), rows=raw_rows,
            source_key='csv:'+work.digest([body.csv_text, body.account_id, str(body.since), str(body.until)])[:60])
    except ValidationError as error:
        raise HTTPException(422, '; '.join(item['msg'] for item in error.errors())) from None
    return preview(value, user, db)


@router.get('/legacy-preview')
def legacy_preview(user=Depends(require('integrations.write')), db=Depends(db_session)):
    account_tenant(user)
    source = work.legacy.connection()
    try:
        result = []
        for provider in work.legacy.PROVIDERS:
            rows = source.execute('SELECT since, until, payload FROM marketplace_reports WHERE tenant=? AND account=? AND provider=? ORDER BY since, until',
                (user['tenant_id'], work.legacy.account_id(provider), provider)).fetchall()
            cards = source.execute('SELECT sku, name, article FROM marketplace_product_names WHERE tenant=? AND account=? AND provider=? ORDER BY sku',
                (user['tenant_id'], work.legacy.account_id(provider), provider)).fetchall()
            result.append({'provider': provider, 'reports': len(rows), 'offers': len(cards),
                'periods': [{'since': row[0], 'until': row[1]} for row in rows],
                'fingerprint': work.digest({'reports': rows, 'cards': cards}),
                'limitation': 'Старые агрегаты сохраняются как история; для операций и прибыли требуется загрузка исходных страниц.'})
        return result
    finally: source.close()


class LegacyConfirmation(BaseModel):
    fingerprints: dict[Literal['wb','ozon'], str]


@router.post('/legacy-import')
def legacy_import(body: LegacyConfirmation, user=Depends(require('integrations.write')), db=Depends(db_session)):
    from ..workspace_models import ImportBatch, SourceSnapshot
    account_tenant(user)
    accounts = {account.provider: account for account in work.ensure_accounts(db, user['tenant_id'])}
    source = work.legacy.connection()
    count = 0
    try:
        for provider, expected in body.fingerprints.items():
            rows = source.execute('SELECT since, until, payload FROM marketplace_reports WHERE tenant=? AND account=? AND provider=? ORDER BY since, until',
                (user['tenant_id'], work.legacy.account_id(provider), provider)).fetchall()
            cards = source.execute('SELECT sku, name, article FROM marketplace_product_names WHERE tenant=? AND account=? AND provider=? ORDER BY sku',
                (user['tenant_id'], work.legacy.account_id(provider), provider)).fetchall()
            # Same sorted source is used for preview and confirmation.
            if expected != work.digest({'reports': rows, 'cards': cards}): raise HTTPException(409, 'Исходные отчёты изменились. Повторите предпросмотр.')
            import json
            for since, until, encoded in rows:
                payload = json.loads(encoded)
                if payload.get('provider') != provider or payload.get('since') != since or payload.get('until') != until:
                    raise HTTPException(422, 'Исходный отчёт не прошёл проверку периода и площадки.')
                stream = 'marketplace-history:'+accounts[provider].id
                key = since+':'+until
                batch = db.scalar(select(ImportBatch).where(ImportBatch.tenant_id == user['tenant_id'], ImportBatch.stream == stream, ImportBatch.source_key == key))
                if not batch:
                    fingerprint = work.digest(payload)
                    batch = ImportBatch(tenant_id=user['tenant_id'], stream=stream, source_key=key, payload_hash=fingerprint, payload=payload, row_count=payload.get('operation_count',0), revision=1)
                    db.add(batch); db.flush()
                    db.add(SourceSnapshot(tenant_id=user['tenant_id'], batch_id=batch.id, payload_hash=fingerprint, payload=payload, revision=1)); count += 1
                elif batch.payload_hash != work.digest(payload): raise HTTPException(409, 'Сохранённая копия отличается. Нужна отдельная сверка версии отчёта.')
            for sku, name, article in cards: work.upsert_offer(db, accounts[provider], sku, article, name, authoritative=True)
        log(db, user, 'marketplace.legacy_imported', {'reports': count, 'providers': sorted(body.fingerprints)})
        db.commit()
        return {'reports_imported': count, 'original_preserved': True}
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Импорт уже выполняется. Повторите запрос.')
    finally: source.close()


@router.post('/jobs/{identity}/retry', status_code=202)
def retry_capture(identity: str, user=Depends(require('marketplace_reports.sync')), db=Depends(db_session)):
    account_tenant(user)
    job = owned(db, Job, identity, user['tenant_id'])
    if job.status != 'failed': raise HTTPException(409, 'Повтор доступен только для остановленного задания.')
    if db.scalar(select(Job.id).where(Job.tenant_id == user['tenant_id'], Job.stream_id == job.stream_id, Job.status.in_(work.ACTIVE))):
        raise HTTPException(409, 'Поток уже выполняет другое задание.')
    try:
        changed = db.execute(update(Job).where(Job.id == identity, Job.tenant_id == user['tenant_id'], Job.status == 'failed').values(
            status='queued', attempts=0, next_attempt_at=now(), lease_token=None, lease_until=None, error=None))
        if not changed.rowcount: raise HTTPException(409, 'Состояние задания изменилось.')
        log(db, user, 'marketplace.capture_retried', {'job_id': identity})
        db.commit(); db.refresh(job)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Этот поток уже запускается.')
    return work.public_job(job)
