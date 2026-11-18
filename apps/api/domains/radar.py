"""Manual evidence radar, with explicit missing values and decimal arithmetic."""
from ..security import effective_roles
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..radar_models import RadarConfig
from ..workspace_models import Idea
from ..security import db_session, require
from ..services.audit import log
from ..services.operations import claim

router = APIRouter(prefix='/ideas/radar', tags=['idea-radar'])
KEYS = ('demand_growth', 'competition', 'margin', 'fit', 'social', 'season_risk')
WEIGHTS = (25, 15, 20, 25, 15, -20)
FactorKey = Literal['demand_growth', 'competition', 'margin', 'fit', 'social', 'season_risk']


class Factor(BaseModel):
    model_config = ConfigDict(extra='forbid')
    weight: Decimal = Field(ge=-100, le=100, max_digits=9, decimal_places=6)
    minimum: Decimal = Field(ge=0, le=1, max_digits=7, decimal_places=6)
    maximum: Decimal = Field(ge=0, le=1, max_digits=7, decimal_places=6)

    @model_validator(mode='after')
    def bounds(self):
        if self.maximum <= self.minimum:
            raise ValueError('Верхняя граница должна превышать нижнюю')
        return self


class ConfigInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=0)
    factors: dict[FactorKey, Factor]

    @model_validator(mode='after')
    def factors_valid(self):
        if set(self.factors) != set(KEYS):
            raise ValueError('Нужны все шесть факторов')
        if any(self.factors[k].weight < 0 for k in KEYS[:-1]) or self.factors['season_risk'].weight > 0:
            raise ValueError('Первые пять весов неотрицательны; сезонный риск — неположительный')
        if sum((self.factors[k].weight for k in KEYS[:-1]), Decimal(0)) <= 0:
            raise ValueError('Сумма положительных весов должна превышать ноль')
        return self


def defaults():
    return {k: {'weight': str(w), 'minimum': '0', 'maximum': '1'} for k, w in zip(KEYS, WEIGHTS)}


def config_dict(row):
    return {'version': row.version if row else 0, 'factors': row.factors if row else defaults(), 'source': 'saved' if row else 'default'}


@router.get('/config')
def get_config(user=Depends(require('ideas.read')), db=Depends(db_session)):
    return config_dict(db.scalar(select(RadarConfig).where(RadarConfig.tenant_id == user['tenant_id'])))


@router.put('/config')
def put_config(body: ConfigInput, user=Depends(require('ideas.write')), db=Depends(db_session)):
    if not effective_roles(user) & {'head', 'admin', 'product_manager'}:
        raise HTTPException(403, 'Политику радара изменяет руководитель или продакт-менеджер')
    row = db.scalar(select(RadarConfig).where(RadarConfig.tenant_id == user['tenant_id']).with_for_update())
    factors = {k: v.model_dump(mode='json') for k, v in body.factors.items()}
    if row:
        claim(db, row, body.version)
        row.factors = factors
    else:
        if body.version != 0:
            raise HTTPException(409, 'Настройка изменилась. Обновите страницу')
        row = RadarConfig(tenant_id=user['tenant_id'], factors=factors, version=1)
        db.add(row)
    try:
        db.flush()
        log(db, user, 'radar.config_saved', {'version': row.version, 'factors': factors})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Настройка уже создана. Обновите страницу')
    return config_dict(row)


def fixed(value):
    return str(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_EVEN))


def assess(idea, factors):
    breakdown, missing, total = [], [], Decimal(0)
    for key in KEYS:
        spec = factors[key]
        weight, low, high = (Decimal(spec[n]) for n in ('weight', 'minimum', 'maximum'))
        raw = idea.components.get(key)
        try:
            value = Decimal(str(raw)) if raw is not None else None
            if value is not None and (not value.is_finite() or value < 0 or value > 1):
                value = None
        except (InvalidOperation, ValueError, TypeError):
            value = None
        normalized = min(Decimal(1), max(Decimal(0), (value - low) / (high - low))) if value is not None else None
        contribution = (normalized * weight).quantize(Decimal('0.01'), rounding=ROUND_HALF_EVEN) if normalized is not None else None
        if contribution is not None:
            total += contribution
        else:
            missing.append(key)
        breakdown.append({'key': key, **spec, 'raw': str(value) if value is not None else None,
                          'normalized': str(normalized) if normalized is not None else None,
                          'contribution': str(contribution) if contribution is not None else None,
                          'clamped': bool(value is not None and (value < low or value > high))})
    return {'id': idea.id, 'title': idea.title, 'status': idea.status, 'idea_version': idea.version,
            'score': fixed(total) if not missing else None, 'known_contribution': fixed(total),
            'complete': not missing, 'missing': missing, 'breakdown': breakdown, 'rank': None}


@router.get('')
def radar(user=Depends(require('ideas.read')), db=Depends(db_session)):
    config = config_dict(db.scalar(select(RadarConfig).where(RadarConfig.tenant_id == user['tenant_id'])))
    rows = [assess(idea, config['factors']) for idea in db.scalars(select(Idea).where(Idea.tenant_id == user['tenant_id']))]
    # Missing evidence has no rank; equal scores share a competition rank.
    rows.sort(key=lambda row: (not row['complete'], -Decimal(row['score'] or '0'), row['title'].casefold(), row['id']))
    previous, rank = None, 0
    for index, row in enumerate(rows, 1):
        if not row['complete']:
            continue
        if row['score'] != previous:
            rank = index
        row['rank'], previous = rank, row['score']
    return {'config': config, 'rows': rows, 'source': 'Ручные оценки команды; внешние рыночные источники не подключены',
            'formula': 'clamp((raw − minimum) / (maximum − minimum), 0, 1) × weight; каждый вклад округляется до 0.01 HALF_EVEN; сумма вкладов',
            'missing_policy': 'При отсутствии любого фактора итоговый балл и место не рассчитываются; показана только сумма известных вкладов'}
