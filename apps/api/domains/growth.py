"""Sales controls, buyer inbox, idea committee and versioned content."""
from ..security import effective_roles
import hashlib
import json
import re
from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import SKU, now
from ..workspace_models import ContentCard, ExternalChange, Idea, ProductPolicy, QualityDocument, Review, SalesDay
from ..security import db_session, require
from ..services.audit import log
from ..services.approval_gates import consume_gate
from ..services.operations import claim, emit, exception_task, money, owned, unit_economics

router = APIRouter(tags=['growth'])
SAFETY_WORDS = ('отрав', 'плесен', 'плесень', 'просроч', 'просрочк', 'аллерг', 'рвот', 'кров', 'госпитал', 'тошнит', 'посторонний предмет')


def scrub(text):
    text = re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-zА-Яа-я]{2,}', '[EMAIL]', text)
    text = re.sub(r'(?<!\w)(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)', '[PHONE]', text)
    return text


class ReviewInput(BaseModel):
    source_id: str = Field(min_length=1, max_length=120)
    channel: Literal['WB', 'Ozon']
    sku_id: str
    text: str = Field(min_length=1, max_length=4000)
    rating: int = Field(ge=1, le=5)


@router.post('/reviews', status_code=201)
def review_create(body: ReviewInput, user=Depends(require('reviews.write')), db=Depends(db_session)):
    owned(db, SKU, body.sku_id, user['tenant_id'])
    existing = db.scalar(select(Review).where(Review.tenant_id == user['tenant_id'], Review.channel == body.channel, Review.source_id == body.source_id))
    if existing: return {'id': existing.id, 'status': existing.status, 'unchanged': True}
    text = scrub(body.text)
    unsafe = any(word in text.casefold() for word in SAFETY_WORDS)
    r = Review(tenant_id=user['tenant_id'], **body.model_dump(exclude={'text'}), text=text, safety_flag=unsafe, status='escalated' if unsafe else 'new')
    db.add(r)
    db.flush()
    if unsafe:
        for role in ['buyer', 'product_manager']: exception_task(db, user['tenant_id'], 'review_escalation', r.id + ':' + role, 'Проверить отзыв о безопасности продукта', role)
    if body.rating < 4: emit(db, user['tenant_id'], 'review.negative_received', {'review_id': r.id, 'safety_flag': unsafe})
    log(db, user, 'review.imported', {'id': r.id, 'safety_flag': unsafe, 'channel': r.channel})
    db.commit()
    return {'id': r.id, 'status': r.status, 'safety_flag': unsafe}


@router.get('/reviews')
def reviews(user=Depends(require('reviews.read')), db=Depends(db_session)):
    return [{k: getattr(r, k) for k in ('id', 'channel', 'sku_id', 'text', 'rating', 'status', 'safety_flag', 'draft', 'version', 'created_at')} for r in db.scalars(select(Review).where(Review.tenant_id == user['tenant_id']).order_by(Review.created_at.desc()))]


class ReviewDraft(BaseModel):
    version: int = Field(ge=1)
    draft: str = Field(min_length=3, max_length=4000)


@router.put('/reviews/{review_id}/draft')
def draft(review_id: str, body: ReviewDraft, user=Depends(require('reviews.write')), db=Depends(db_session)):
    r = owned(db, Review, review_id, user['tenant_id'])
    claim(db, r, body.version)
    r.draft = scrub(body.draft)
    if not r.safety_flag: r.status = 'draft'
    log(db, user, 'review.draft_saved', {'id': r.id, 'version': r.version})
    db.commit()
    return {'version': r.version, 'status': r.status, 'sent': False}


class SalesInput(BaseModel):
    sku_id: str
    channel: Literal['WB', 'Ozon']
    account: str = Field(default='main', min_length=1, max_length=100)
    day: date
    units: int = Field(ge=0, le=10000000)
    stock: int = Field(ge=0, le=10000000)
    revenue: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    ad_spend: Decimal = Field(default=Decimal('0'), ge=0, max_digits=18, decimal_places=2)
    clicks: int = Field(default=0, ge=0)


@router.post('/sales/days')
def sales_import(body: SalesInput, user=Depends(require('sales.write')), db=Depends(db_session)):
    owned(db, SKU, body.sku_id, user['tenant_id'])
    row = db.scalar(select(SalesDay).where(SalesDay.tenant_id == user['tenant_id'], SalesDay.sku_id == body.sku_id, SalesDay.channel == body.channel, SalesDay.account == body.account, SalesDay.day == body.day).with_for_update())
    if row:
        for k, v in body.model_dump().items(): setattr(row, k, v)
    else: db.add(SalesDay(tenant_id=user['tenant_id'], **body.model_dump()))
    log(db, user, 'sales.day_imported', {'sku_id': body.sku_id, 'day': str(body.day), 'channel': body.channel})
    db.commit()
    return {'ok': True}


@router.get('/sales/monitor')
def sales_monitor(user=Depends(require('sales.read')), db=Depends(db_session)):
    tenant = user['tenant_id']
    policies = {p.sku_id: p for p in db.scalars(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant))}
    days = db.scalars(select(SalesDay).where(SalesDay.tenant_id == tenant).order_by(SalesDay.day)).all()
    result = []
    for sku in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status != 'archived')):
        observations = [d for d in days if d.sku_id == sku.id]
        latest = max((d.day for d in observations), default=None)
        from datetime import timedelta
        recent = [d for d in observations if latest and latest - timedelta(days=13) <= d.day <= latest]
        distinct = {d.day for d in recent}
        avg = Decimal(sum(d.units for d in recent)) / len(distinct) if distinct else Decimal(0)
        revenue = sum((d.revenue for d in recent), Decimal(0))
        spend = sum((d.ad_spend for d in recent), Decimal(0))
        p = policies.get(sku.id)
        daily = {}
        for d in observations:
            item = daily.setdefault(d.day, {'revenue': Decimal(0), 'ads': Decimal(0), 'clicks': 0})
            item['revenue'] += d.revenue
            item['ads'] += d.ad_spend
            item['clicks'] += d.clicks
        dates = sorted(daily)[-3:]
        streak = bool(p and len(dates) == 3 and dates[-1] - dates[0] == timedelta(days=2) and all(daily[d]['clicks'] >= 30 and daily[d]['revenue'] > 0 and daily[d]['ads'] / daily[d]['revenue'] * 100 > p.max_drr_pct for d in dates))
        result.append({'sku_id': sku.id, 'code': sku.code, 'name': sku.name, 'stock': sku.stock, 'average_daily_units': str(money(avg)), 'cover_days': str(money(Decimal(sku.stock) / avg)) if avg else None, 'drr_pct': str(money(spend / revenue * 100)) if revenue else None, 'drr_exceeded_3_days': streak, 'price': str(sku.price), 'price_floor': str(p.price_floor) if p else None, 'price_ceiling': str(p.price_ceiling) if p else None, 'stock_risk': bool(p and avg and Decimal(sku.stock) / avg < p.lead_days), 'observed_days': len(distinct), 'updated_at': latest, 'period': 'Последние 14 календарных дней относительно последнего наблюдения'})
    return result


class PricePreview(BaseModel):
    sku_id: str
    system: Literal['wb', 'ozon']
    price: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    idempotency_key: str = Field(min_length=8, max_length=120)


@router.post('/sales/price-preview')
def price_preview(body: PricePreview, user=Depends(require('sales.write')), db=Depends(db_session)):
    sku = owned(db, SKU, body.sku_id, user['tenant_id'])
    p = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == user['tenant_id'], ProductPolicy.sku_id == sku.id))
    if not p: raise HTTPException(422, 'Сначала заполните ценовой коридор SKU')
    if not p.price_floor <= body.price <= p.price_ceiling: raise HTTPException(422, 'Цена вне разрешённого коридора')
    existing = db.scalar(select(ExternalChange).where(ExternalChange.tenant_id == user['tenant_id'], ExternalChange.idempotency_key == body.idempotency_key))
    if existing:
        if existing.object_ref != body.sku_id or existing.system != body.system or existing.after != {'price': str(money(body.price))}: raise HTTPException(409, 'Ключ уже использован для другого изменения')
        return {'id': existing.id, 'dry_run': True, 'status': existing.status}
    step = abs(body.price - sku.price) / sku.price * 100
    status = 'approval_required' if step > p.max_price_step_pct else 'preview'
    change = ExternalChange(tenant_id=user['tenant_id'], idempotency_key=body.idempotency_key, system=body.system, operation='price', object_ref=sku.id, before={'price': str(sku.price)}, after={'price': str(money(body.price))}, actor=user['id'], status=status)
    db.add(change)
    db.flush()
    if status == 'approval_required': exception_task(db, user['tenant_id'], 'price_change_approve', change.id, f'Согласовать изменение цены {sku.code} на {money(step)}%', 'product_manager')
    log(db, user, 'price.previewed', {'id': change.id, 'before': change.before, 'after': change.after, 'status': status, 'dry_run': True})
    db.commit()
    return {'id': change.id, 'dry_run': True, 'status': status, 'step_pct': str(money(step)), 'margin_verified': False, 'reason': 'Предпросмотр; тарифы и себестоимость на дату не подключены, отправка выключена'}


@router.get('/sales/changes')
def changes(user=Depends(require('sales.read')), db=Depends(db_session)):
    return [{k: getattr(c, k) for k in ('id', 'system', 'operation', 'object_ref', 'before', 'after', 'status', 'created_at')} for c in db.scalars(select(ExternalChange).where(ExternalChange.tenant_id == user['tenant_id']).order_by(ExternalChange.created_at.desc()))]


class IdeaInput(BaseModel):
    request_id: str | None = Field(default=None, min_length=8, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    concept: str = Field(min_length=3, max_length=4000)
    price: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    cost: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    fees_pct: Decimal = Field(default=Decimal('30'), ge=0, le=100)
    min_margin_pct: Decimal = Field(default=Decimal('20'), ge=0, le=100)
    components: dict[Literal['demand_growth', 'competition', 'margin', 'fit', 'social', 'season_risk'], Decimal] = Field(default_factory=dict)
    category: str | None = Field(default=None, max_length=100)  # IR23: market research inputs
    audience: str | None = Field(default=None, max_length=300)

    @model_validator(mode='after')
    def components_range(self):
        if any(v < 0 or v > 1 for v in self.components.values()): raise ValueError('Компоненты скоринга должны быть от 0 до 1')
        return self


def idea_dict(i):
    economics = unit_economics(i.price, i.cost, i.fees_pct)
    weights = {'demand_growth': 25, 'competition': 15, 'margin': 20, 'fit': 25, 'social': 15, 'season_risk': -20}
    contributions = {k: str(money(Decimal(str(i.components.get(k, 0))) * v)) for k, v in weights.items()}
    return {**{k: getattr(i, k) for k in ('id', 'title', 'concept', 'status', 'reason', 'version', 'components')}, 'category': getattr(i, 'category', '') or '', 'audience': getattr(i, 'audience', '') or '', 'price': str(i.price), 'cost': str(i.cost), 'fees_pct': str(i.fees_pct), 'min_margin_pct': str(i.min_margin_pct), 'economics': economics, 'score': str(money(sum((Decimal(v) for v in contributions.values()), Decimal(0)))), 'contributions': contributions, 'score_source': 'Введённые командой оценки; рыночные источники не подключены'}


@router.post('/ideas', status_code=201)
def idea_create(body: IdeaInput, user=Depends(require('ideas.write')), db=Depends(db_session)):
    from ..workspace_models import ImportBatch
    from ..services.sku_matrix import digest
    from ..services.catalog_code_reservation import writer_lease
    writer_lease(db)
    fingerprint = digest(body.model_dump(mode='json'))
    if body.request_id:
        old = db.scalar(select(ImportBatch).where(ImportBatch.tenant_id == user['tenant_id'], ImportBatch.stream == 'ideas:creation', ImportBatch.source_key == body.request_id))
        if old:
            if old.payload_hash != fingerprint: raise HTTPException(409, 'Ключ уже использован для другой идеи')
            return idea_dict(owned(db, Idea, old.payload['id'], user['tenant_id']))
    i = Idea(tenant_id=user['tenant_id'], **body.model_dump(exclude={'components','request_id','category','audience'}), components={k: str(v) for k, v in body.components.items()},
             category=(body.category or '').strip(), audience=(body.audience or '').strip())
    db.add(i)
    db.flush()
    from ..services.committee_admission import enroll_new
    enroll_new(db, user, i)
    if body.request_id: db.add(ImportBatch(tenant_id=user['tenant_id'], stream='ideas:creation', source_key=body.request_id, payload_hash=fingerprint, payload={'id':i.id}, row_count=1))
    log(db, user, 'idea.created', {'title': body.title})
    db.commit()
    return idea_dict(i)


@router.get('/ideas')
def ideas(user=Depends(require('ideas.read')), db=Depends(db_session)):
    records = [idea_dict(i) for i in db.scalars(select(Idea).where(Idea.tenant_id == user['tenant_id']))]
    for item in records:
        item['similar_archived'] = [i['id'] for i in records if i['status'] == 'rejected' and i['title'].casefold().strip() == item['title'].casefold().strip()]
    return sorted(records, key=lambda i: Decimal(i['score']), reverse=True)


class IdeaAction(BaseModel):
    version: int = Field(ge=1)
    action: Literal['submit', 'approve', 'reject']
    reason: str = Field(default='', max_length=2000)


@router.patch('/ideas/{idea_id}')
def idea_action(idea_id: str, body: IdeaAction, user=Depends(require('ideas.write')), db=Depends(db_session)):
    i = owned(db, Idea, idea_id, user['tenant_id'])
    if i.committee_managed:
        from ..services.committee_admission import legacy_transition
        legacy_transition(db, user, i, body)
        db.commit()
        return idea_dict(i)
    if body.action != 'submit' and not effective_roles(user) & {'head', 'admin'}: raise HTTPException(403, 'Решение принимает руководитель')
    if body.action == 'submit' and i.status != 'draft': raise HTTPException(422, 'Идея уже отправлена')
    if body.action != 'submit' and i.status != 'committee': raise HTTPException(422, 'Идея не на комитете')
    if body.action == 'reject' and not body.reason.strip(): raise HTTPException(422, 'Укажите причину отклонения')
    if body.action == 'approve': consume_gate(db, user, 'idea', i, 'approve')
    claim(db, i, body.version)
    i.status = {'submit': 'committee', 'approve': 'approved', 'reject': 'rejected'}[body.action]
    i.reason = body.reason
    if body.action == 'submit': exception_task(db, user['tenant_id'], 'idea_committee_review', i.id, 'Рассмотреть идею: ' + i.title, 'head')
    else:
        from ..services.operations import resolve_task
        resolve_task(db, user['tenant_id'], 'idea_committee_review', i.id)
        if body.action == 'approve':
            exception_task(db, user['tenant_id'], 'idea_sku_request', i.id, 'Создать SKU по идее: ' + i.title, 'product_manager')
            exception_task(db, user['tenant_id'], 'idea_supplier_search', i.id, 'Найти поставщика: ' + i.title, 'buyer')
    log(db, user, 'idea.decision', {'id': i.id, **body.model_dump()})
    db.commit()
    return idea_dict(i)


class CardInput(BaseModel):
    sku_id: str
    channel: Literal['WB', 'Ozon']
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=4000)
    facts: dict[str, str] = Field(default_factory=dict, max_length=50)

    @model_validator(mode='after')
    def claims(self):
        prohibited = ('лечит', 'излечивает', 'гарантирует похудение')
        if any(w in (self.title + ' ' + self.description).casefold() for w in prohibited): raise ValueError('Формулировка входит в проектный список запрещённых обещаний')
        if any(len(k) > 100 or len(v) > 500 for k, v in self.facts.items()): raise ValueError('Слишком длинный атрибут')
        return self


@router.post('/content-cards', status_code=201)
def card_create(body: CardInput, user=Depends(require('content.write')), db=Depends(db_session)):
    sku = owned(db, SKU, body.sku_id, user['tenant_id'])
    if sku.status == 'archived': raise HTTPException(409, 'Архивный товар нельзя изменять')
    c = ContentCard(tenant_id=user['tenant_id'], **body.model_dump())
    db.add(c)
    log(db, user, 'content.created', {'sku_id': c.sku_id, 'channel': c.channel})
    db.commit()
    return {'id': c.id, 'version': c.version}


@router.get('/content-cards')
def cards(user=Depends(require('content.read')), db=Depends(db_session)):
    return [{k: getattr(c, k) for k in ('id', 'sku_id', 'channel', 'title', 'description', 'facts', 'status', 'version', 'approved_by', 'updated_at')} for c in db.scalars(select(ContentCard).where(ContentCard.tenant_id == user['tenant_id']).order_by(ContentCard.updated_at.desc()))]


class CardUpdate(CardInput):
    version: int = Field(ge=1)


@router.put('/content-cards/{card_id}')
def card_update(card_id: str, body: CardUpdate, user=Depends(require('content.write')), db=Depends(db_session)):
    c = owned(db, ContentCard, card_id, user['tenant_id'])
    if c.sku_id != body.sku_id or c.channel != body.channel: raise HTTPException(422, 'Создайте другую карточку для другого товара или площадки')
    claim(db, c, body.version)
    for key, value in body.model_dump(exclude={'version'}).items(): setattr(c, key, value)
    c.status, c.approved_by = 'draft', None
    from ..services.operations import resolve_task
    resolve_task(db, user['tenant_id'], 'content_review', c.id)
    log(db, user, 'content.updated', {'id': c.id, 'version': c.version})
    db.commit()
    return {'version': c.version, 'status': c.status}


class CardApprove(BaseModel):
    version: int = Field(ge=1)


@router.post('/content-cards/{card_id}/approve')
def card_approve(card_id: str, body: CardApprove, user=Depends(require('content.write')), db=Depends(db_session)):
    if not effective_roles(user) & {'product_manager', 'head', 'admin'}: raise HTTPException(403, 'Карточку утверждает продакт-менеджер')
    c = owned(db, ContentCard, card_id, user['tenant_id'])
    if c.status not in ('draft','in_review'): raise HTTPException(422, 'Карточка уже утверждена или возвращена на доработку')
    from ..services.recurring_v2 import today
    day = today()
    valid_doc = db.scalar(select(QualityDocument).where(QualityDocument.tenant_id == user['tenant_id'], QualityDocument.sku_id == c.sku_id, QualityDocument.kind.in_(['declaration', 'certificate']), QualityDocument.valid_from <= day, QualityDocument.valid_until >= day))
    if not valid_doc: raise HTTPException(422, 'Нет действующей декларации или сертификата; требуется проверка документов')
    from ..services.content_quality import require_ready
    require_ready(db, user['tenant_id'], c)
    consume_gate(db, user, 'content_card', c, 'approve')
    claim(db, c, body.version)
    c.status, c.approved_by = 'approved', user['id']
    from ..services.operations import resolve_task
    resolve_task(db, user['tenant_id'], 'content_review', c.id)
    log(db, user, 'content.approved', {'id': c.id, 'version': c.version, 'published': False})
    db.commit()
    return {'version': c.version, 'status': c.status, 'published': False, 'validation': 'Внутреннее согласование; атрибуты и требования площадки ещё не проверены API'}
