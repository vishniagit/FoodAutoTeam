"""Sales controls, buyer inbox, idea committee and versioned content."""
from ..security import effective_roles
import re
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from ..workspace_models import Idea
from ..security import db_session, require
from ..services.audit import log
from ..services.approval_gates import consume_gate
from ..services.operations import claim, exception_task, money, owned, unit_economics

router = APIRouter(tags=['growth'])
SAFETY_WORDS = ('отрав', 'плесен', 'плесень', 'просроч', 'просрочк', 'аллерг', 'рвот', 'кров', 'госпитал', 'тошнит', 'посторонний предмет')


def scrub(text):
    text = re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-zА-Яа-я]{2,}', '[EMAIL]', text)
    text = re.sub(r'(?<!\w)(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)', '[PHONE]', text)
    return text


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


class IdeaAction(BaseModel):
    version: int = Field(ge=1)
    action: Literal['submit', 'approve', 'reject']
    reason: str = Field(default='', max_length=2000)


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
