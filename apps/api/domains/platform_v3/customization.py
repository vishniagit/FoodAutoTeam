"""Release 9: saved views of registries and custom fields."""
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ...security import actor, db_session
from ...services import customization as service

router = APIRouter(tags=['platform-customization'])
Registry = Literal['products', 'tasks', 'expenses', 'suppliers', 'supply', 'feedback', 'sales', 'finance']
EntityName = Literal['product', 'task', 'supplier', 'expense']


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


def trimmed(value):
    value = value.strip() if isinstance(value, str) else value
    if value == '': raise ValueError('Название не может быть пустым')
    return value


class ViewCreate(Strict):
    registry: Registry
    name: str = Field(min_length=1, max_length=80)
    state: dict[str, Any] = Field(default_factory=dict)
    shared: bool = False
    _name = field_validator('name')(trimmed)


class ViewUpdate(Strict):
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    state: dict[str, Any] | None = None
    shared: bool | None = None
    position: int | None = Field(default=None, ge=0, le=1000)
    _name = field_validator('name')(trimmed)


class FieldCreate(Strict):
    entity: EntityName
    label: str = Field(min_length=1, max_length=80)
    type: Literal['text', 'number', 'date', 'select', 'url', 'bool']
    options: list[str] = Field(default_factory=list, max_length=50)
    required: bool = False
    scope: str | None = Field(default=None, max_length=40)
    _label = field_validator('label')(trimmed)


class FieldUpdate(Strict):
    version: int = Field(ge=1)
    label: str | None = Field(default=None, min_length=1, max_length=80)
    options: list[str] | None = Field(default=None, max_length=50)
    required: bool | None = None
    active: bool | None = None
    position: int | None = Field(default=None, ge=0, le=1000)
    _label = field_validator('label')(trimmed)


class ValuesInput(Strict):
    values: dict[str, Any] = Field(max_length=50)
    versions: dict[str, int] | None = None


@router.get('/views')
def list_views(registry: Registry, user=Depends(actor), db=Depends(db_session)):
    """Personal and shared views of a registry (columns, filters, sort, grouping)."""
    return jsonable_encoder(service.views(db, user, registry))


@router.post('/views', status_code=201)
def create_view(body: ViewCreate, user=Depends(actor), db=Depends(db_session)):
    result = service.create_view(db, user, body); db.commit()
    return jsonable_encoder(result)


@router.patch('/views/{identity}')
def update_view(identity: str, body: ViewUpdate, user=Depends(actor), db=Depends(db_session)):
    result = service.update_view(db, user, identity, body); db.commit()
    return jsonable_encoder(result)


@router.delete('/views/{identity}')
def delete_view(identity: str, version: int = Query(ge=1), user=Depends(actor), db=Depends(db_session)):
    result = service.delete_view(db, user, identity, version); db.commit()
    return result


@router.get('/custom-fields')
def list_fields(entity: EntityName, all: bool = False, user=Depends(actor), db=Depends(db_session)):
    """Company fields of products, tasks, suppliers or expenses."""
    return service.fields(db, user, entity, include_inactive=all)


@router.post('/custom-fields', status_code=201)
def create_field(body: FieldCreate, user=Depends(actor), db=Depends(db_session)):
    result = service.create_field(db, user, body); db.commit()
    return result


@router.patch('/custom-fields/{identity}')
def update_field(identity: str, body: FieldUpdate, user=Depends(actor), db=Depends(db_session)):
    result = service.update_field(db, user, identity, body); db.commit()
    return result


@router.get('/custom-fields/values')
def field_values(entity: EntityName, ids: str = Query(max_length=40000), user=Depends(actor), db=Depends(db_session)):
    """Values for up to 500 objects: {object_id: {field_key: {value, version}}}."""
    return jsonable_encoder(service.values(db, user, entity, [i for i in ids.split(',') if i]))


@router.put('/custom-fields/values/{entity}/{object_id}')
def save_field_values(entity: EntityName, object_id: str, body: ValuesInput, user=Depends(actor), db=Depends(db_session)):
    result = service.save_values(db, user, entity, object_id, body); db.commit()
    return jsonable_encoder(result)
