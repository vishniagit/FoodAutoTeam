from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select, func, update
from sqlalchemy.exc import IntegrityError
from ..models import SKU
from ..workspace_models import Review, Idea
from ..review_analysis_models import ReviewAnalysis, ReviewIdeaLink, ReviewLexicon
from ..security import db_session, permissions, require
from ..services.audit import log
from ..services.operations import owned
from ..services.review_analysis import DEFAULT_TOPICS, analyze, fingerprint, normalize
from .growth import scrub, IdeaInput

router = APIRouter(prefix='/review-analysis', tags=['review-analysis'])


class Topic(BaseModel):
    model_config = ConfigDict(extra='forbid')
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{1,39}$')
    name: str = Field(min_length=2, max_length=100)
    terms: list[str] = Field(min_length=1, max_length=20)

    @field_validator('name')
    @classmethod
    def meaningful_name(cls, value):
        if len(value.strip()) < 2: raise ValueError('Укажите название темы')
        return value.strip()

    @field_validator('terms')
    @classmethod
    def clean_terms(cls, values):
        values = [normalize(value.strip()) for value in values]
        if any(len(value)<2 or len(value)>60 for value in values) or len(set(values)) != len(values):
            raise ValueError('Укажите уникальные подстроки длиной 2–60 символов')
        return values


class LexiconInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=0)
    source: str = Field(min_length=3, max_length=500)
    topics: list[Topic] = Field(min_length=1, max_length=12)

    @model_validator(mode='after')
    def unique_keys(self):
        keys = [topic.key for topic in self.topics]
        if 'safety' in keys or len(set(keys)) != len(keys): raise ValueError('Ключи тем уникальны; safety зарезервирован')
        if len(self.source.strip()) < 3: raise ValueError('Укажите источник словаря')
        return self


class RunInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sku_id: str | None = None
    limit: int = Field(default=500, ge=1, le=1000)


class IdeaCreate(IdeaInput):
    model_config = ConfigDict(extra='forbid')
    cluster_id: str
    fees_pct: Decimal = Field(ge=0, le=100, max_digits=8, decimal_places=2)
    min_margin_pct: Decimal = Field(ge=0, le=100, max_digits=8, decimal_places=2)
    concept: str = Field(min_length=3, max_length=2500)

    @field_validator('title', 'concept')
    @classmethod
    def meaningful_idea(cls, value):
        if len(value.strip()) < 3: raise ValueError('Заполните название и концепцию')
        return value.strip()


def lexicon(db, tenant):
    row = db.scalar(select(ReviewLexicon).where(ReviewLexicon.tenant_id == tenant))
    return {'version': row.version, 'source': row.source, 'topics': row.topics} if row else {
        'version': 0, 'source': 'Начальный инженерный словарь v1; требуется проверка команды', 'topics': DEFAULT_TOPICS}


def serialize(db, row):
    return {'id': row.id, 'algorithm_version': row.algorithm_version, 'lexicon': row.input_snapshot['lexicon'],
        'result': row.result_snapshot, 'created_at': row.created_at,
        'idea_links': [{'cluster_id': link.cluster_id, 'idea_id': link.idea_id} for link in db.scalars(select(ReviewIdeaLink).where(
            ReviewIdeaLink.tenant_id == row.tenant_id, ReviewIdeaLink.analysis_id == row.id))]}


@router.get('/lexicon')
def get_lexicon(response: Response, user=Depends(require('reviews.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'; return lexicon(db, user['tenant_id'])


@router.put('/lexicon')
def save_lexicon(body: LexiconInput, user=Depends(require('reviews.write')), db=Depends(db_session)):
    row = db.scalar(select(ReviewLexicon).where(ReviewLexicon.tenant_id == user['tenant_id']))
    values = {'topics': [topic.model_dump() for topic in body.topics], 'source': body.source.strip()}
    if row is None:
        if body.version != 0: raise HTTPException(409, 'Словарь изменился')
        row = ReviewLexicon(tenant_id=user['tenant_id'], **values); db.add(row)
    else:
        changed = db.execute(update(ReviewLexicon).where(ReviewLexicon.id == row.id, ReviewLexicon.tenant_id == user['tenant_id'],
            ReviewLexicon.version == body.version).values(**values, version=body.version+1), execution_options={'synchronize_session': False})
        if not changed.rowcount: raise HTTPException(409, 'Словарь изменился')
    log(db, user, 'review.lexicon_updated', {'version': body.version+1, 'source': values['source'], 'topic_count': len(body.topics)})
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Словарь уже создан')
    return lexicon(db, user['tenant_id'])


@router.post('/runs', status_code=201)
def run(body: RunInput, user=Depends(require('reviews.write')), db=Depends(db_session)):
    if body.sku_id: owned(db, SKU, body.sku_id, user['tenant_id'])
    conditions = [Review.tenant_id == user['tenant_id']]
    if body.sku_id: conditions.append(Review.sku_id == body.sku_id)
    total = db.scalar(select(func.count()).select_from(Review).where(*conditions))
    records = list(db.scalars(select(Review).where(*conditions).order_by(Review.created_at.desc(), Review.id).limit(body.limit)))
    snapshot = {'algorithm_version': 'lexical-topics-v1', 'lexicon': lexicon(db, user['tenant_id']), 'total_count': total,
        'reviews': sorted([{'id': row.id, 'version': row.version, 'sku_id': row.sku_id,
            'text': scrub(row.text), 'rating': row.rating, 'safety_flag': row.safety_flag} for row in records], key=lambda row: row['id'])}
    key = fingerprint(snapshot)
    existing = db.scalar(select(ReviewAnalysis).where(ReviewAnalysis.tenant_id == user['tenant_id'], ReviewAnalysis.fingerprint == key))
    if existing: return {**serialize(db, existing), 'unchanged': True}
    row = ReviewAnalysis(tenant_id=user['tenant_id'], fingerprint=key, input_snapshot=snapshot, result_snapshot=analyze(snapshot))
    db.add(row)
    log(db, user, 'review.analysis_created', {'fingerprint': key, 'review_count': len(records), 'ai_used': False})
    try: db.commit()
    except IntegrityError:
        db.rollback(); existing = db.scalar(select(ReviewAnalysis).where(ReviewAnalysis.tenant_id == user['tenant_id'], ReviewAnalysis.fingerprint == key))
        if existing: return {**serialize(db, existing), 'unchanged': True}
        raise HTTPException(409, 'Анализ уже запущен')
    return {**serialize(db, row), 'unchanged': False}


@router.get('/runs')
def list_runs(response: Response, user=Depends(require('reviews.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return [serialize(db, row) for row in db.scalars(select(ReviewAnalysis).where(ReviewAnalysis.tenant_id == user['tenant_id']).order_by(ReviewAnalysis.created_at.desc()))]


@router.get('/runs/{identity}/replay')
def replay(identity: str, user=Depends(require('reviews.read')), db=Depends(db_session)):
    row = owned(db, ReviewAnalysis, identity, user['tenant_id'])
    if row.algorithm_version != 'lexical-topics-v1': raise HTTPException(409, 'Неподдерживаемая версия алгоритма')
    result = analyze(row.input_snapshot)
    return {'matches': result == row.result_snapshot, 'result': result}


@router.post('/runs/{identity}/ideas', status_code=201)
def create_idea(identity: str, body: IdeaCreate, user=Depends(require('reviews.read')), db=Depends(db_session)):
    if 'ideas.write' not in permissions(user): raise HTTPException(403, 'Нет права создавать идеи')
    row = owned(db, ReviewAnalysis, identity, user['tenant_id'])
    cluster = next((item for item in row.result_snapshot['clusters'] if item['id'] == body.cluster_id), None)
    if not cluster: raise HTTPException(404, 'Кластер не найден')
    # A transport key must not change the business identity of a cluster idea
    # or invalidate links saved before IdeaInput acquired request_id.
    request_key = fingerprint(body.model_dump(mode='json', exclude={'request_id'}))
    existing = db.scalar(select(ReviewIdeaLink).where(ReviewIdeaLink.tenant_id == user['tenant_id'],
        ReviewIdeaLink.analysis_id == row.id, ReviewIdeaLink.cluster_id == body.cluster_id))
    if existing:
        if existing.request_fingerprint != request_key: raise HTTPException(409, 'По кластеру уже создана другая карточка идеи')
        return {'idea_id': existing.idea_id, 'unchanged': True}
    owned(db, SKU, cluster['sku_id'], user['tenant_id'])
    brief = f"\n\nИсточник: анализ {row.id}, тема «{cluster['name']}», {cluster['count']} отзывов; оценок 1–3: {cluster['negative_count']}."
    if cluster['safety_count']: brief += '\nЕсть сигналы безопасности: требуется отдельная проверка, идея не заменяет эскалацию.'
    for evidence in cluster['evidence']:
        brief += f"\nОтзыв {evidence['review_id']} v{evidence['version']}: «{evidence['quote']}»"
    concept = body.concept + brief
    if len(concept)>4000: raise HTTPException(422, 'Сократите концепцию: с источниками она превышает 4000 символов')
    idea = Idea(tenant_id=user['tenant_id'], **body.model_dump(exclude={'cluster_id','concept','components','request_id'}),
        concept=concept, components={key: str(value) for key, value in body.components.items()})
    db.add(idea); db.flush()
    from ..services.committee_admission import enroll_new
    enroll_new(db, user, idea)
    db.add(ReviewIdeaLink(tenant_id=user['tenant_id'], analysis_id=row.id, cluster_id=body.cluster_id,
        idea_id=idea.id, request_fingerprint=request_key))
    log(db, user, 'review.idea_created', {'analysis_id': row.id, 'cluster_id': body.cluster_id, 'idea_id': idea.id, 'status': 'draft'})
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Идея по кластеру уже создана')
    return {'idea_id': idea.id, 'status': idea.status, 'unchanged': False}
