"""Technical completeness is not a legal or laboratory validation."""
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..food_models import FoodSpecification
from ..models import SKU
from ..security import db_session, require
from ..services.audit import log

router = APIRouter(prefix='/food-specs', tags=['food-specs'])


class SpecInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=0)
    ingredients: str | None = Field(default=None, max_length=4000)
    allergens: list[str] | None = Field(default=None, max_length=30)
    energy_kcal: Decimal | None = Field(default=None, ge=0, le=10000, max_digits=10, decimal_places=2)
    protein_g: Decimal | None = Field(default=None, ge=0, le=100, max_digits=8, decimal_places=2)
    fat_g: Decimal | None = Field(default=None, ge=0, le=100, max_digits=8, decimal_places=2)
    carbs_g: Decimal | None = Field(default=None, ge=0, le=100, max_digits=8, decimal_places=2)
    net_weight_g: Decimal | None = Field(default=None, gt=0, le=10000000, max_digits=12, decimal_places=2)
    shelf_life_days: int | None = Field(default=None, ge=1, le=3650)
    storage: str | None = Field(default=None, max_length=2000)
    manufacturer_name: str | None = Field(default=None, max_length=300)
    manufacturer_address: str | None = Field(default=None, max_length=1000)
    source_note: str | None = Field(default=None, max_length=2000)
    facts_confirmed: bool = False

    @field_validator('ingredients', 'storage', 'manufacturer_name', 'manufacturer_address', 'source_note')
    @classmethod
    def trim(cls, value):
        return value.strip() or None if value is not None else None

    @field_validator('allergens')
    @classmethod
    def validate_allergens(cls, value):
        if value is None:
            return None
        cleaned = [item.strip() for item in value]
        if any(not item or len(item) > 120 for item in cleaned):
            raise ValueError('Название аллергена должно содержать от 1 до 120 символов')
        if len({item.casefold() for item in cleaned}) != len(cleaned):
            raise ValueError('Аллергены не должны повторяться')
        return cleaned


REQUIRED = ['ingredients', 'allergens', 'energy_kcal', 'protein_g', 'fat_g', 'carbs_g',
            'net_weight_g', 'shelf_life_days', 'storage', 'manufacturer_name', 'manufacturer_address', 'facts_confirmed']


def presentation(row, sku):
    result = SpecInput(version=0).model_dump() if row is None else {
        key: str(getattr(row, key)) if isinstance(getattr(row, key), Decimal) else getattr(row, key)
        for key in SpecInput.model_fields}
    missing = [key for key in REQUIRED if result[key] is None or (key == 'facts_confirmed' and not result[key])]
    return {**result, 'sku_id': sku.id, 'sku_status': sku.status, 'missing_fields': missing,
            'technical_complete': not missing, 'legal_validation': False}


def owned_sku(db, sku_id, tenant, lock=False):
    query = select(SKU).where(SKU.tenant_id == tenant, SKU.id == sku_id)
    sku = db.scalar(query.with_for_update() if lock else query)
    if sku is None:
        raise HTTPException(404, 'Товар не найден')
    return sku


def owned_spec(db, sku_id, tenant):
    return db.scalar(select(FoodSpecification).where(FoodSpecification.tenant_id == tenant,
                                                    FoodSpecification.sku_id == sku_id))


@router.get('/{sku_id}')
def get_spec(sku_id: str, response: Response, user=Depends(require('catalog.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    sku = owned_sku(db, sku_id, user['tenant_id'])
    return presentation(owned_spec(db, sku_id, user['tenant_id']), sku)


@router.put('/{sku_id}')
def save_spec(sku_id: str, body: SpecInput, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return write_spec(sku_id, body, user, db)


def write_spec(sku_id, body, user, db, *, commit=True):
    sku = owned_sku(db, sku_id, user['tenant_id'], lock=True)
    if sku.status == 'archived':
        raise HTTPException(409, 'Архивный товар нельзя изменять')
    row = owned_spec(db, sku_id, user['tenant_id'])
    if body.version != (row.version if row else 0):
        raise HTTPException(409, 'Спецификация изменилась. Обновите данные')
    values = body.model_dump(exclude={'version'})
    if body.facts_confirmed:
        missing = [key for key in REQUIRED if key != 'facts_confirmed' and values[key] is None]
        if missing or not body.source_note:
            raise HTTPException(422, 'Перед подтверждением заполните обязательные данные и источник; неполные сведения сохраните черновиком')
    changed = [key for key, value in values.items() if row is None or getattr(row, key) != value]
    try:
        if row is None:
            row = FoodSpecification(tenant_id=user['tenant_id'], sku_id=sku_id, **values)
            db.add(row)
            db.flush()
        else:
            result = db.execute(update(FoodSpecification).where(FoodSpecification.id == row.id,
                FoodSpecification.tenant_id == user['tenant_id'], FoodSpecification.version == body.version)
                .values(**values, version=body.version + 1))
            if result.rowcount != 1:
                raise HTTPException(409, 'Спецификация изменилась. Обновите данные')
            db.refresh(row)
        log(db, user, 'food_spec.updated', {'sku_id': sku_id, 'version': row.version, 'changed_fields': changed})
        if commit: db.commit()
    except IntegrityError:
        if commit: db.rollback()
        raise HTTPException(409, 'Спецификация уже создана. Обновите данные')
    return presentation(row, sku)
