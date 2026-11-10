"""Private financial link configuration and explicit reviewed applications."""
from typing import Literal
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, Response, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import IntegrityError
from ..security import db_session, require
from ..services import finance_sources as service, finance_sources_review as review

router = APIRouter(prefix='/v2/finance/cash-ledger/linked-sources', tags=['linked-financial-sources'])


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Schedule(Strict):
    hour: int = Field(default=9, ge=0, le=23, strict=True)
    minute: int = Field(default=0, ge=0, le=59, strict=True)
    timezone: Literal['Europe/Moscow'] = 'Europe/Moscow'


class Create(Strict):
    name: str = Field(min_length=3, max_length=200)
    url: str = Field(min_length=20, max_length=2000)
    selected_sheets: list[str] = Field(default_factory=lambda: list(service.DEFAULT_SHEETS), min_length=1, max_length=12)
    profile: Literal['team_finance_v1'] = 'team_finance_v1'
    private: Literal[True] = True
    legacy_import_id: str | None = Field(default=None, max_length=100)
    account_mapping: dict[str, str] = Field(default_factory=dict, max_length=30)
    schedule: Schedule = Field(default_factory=Schedule)

    @model_validator(mode='after')
    def fields(self):
        if len(set(self.selected_sheets)) != len(self.selected_sheets) or any(not item.strip() or len(item) > 200 for item in self.selected_sheets):
            raise ValueError('Выберите разные непустые названия листов')
        if any(not key.strip() or not value.strip() or len(key)>100 or len(value)>100 for key,value in self.account_mapping.items()):
            raise ValueError('Нужны точные коды счетов')
        return self


class Patch(Strict):
    version: int = Field(ge=1, strict=True)
    name: str | None = Field(default=None, min_length=3, max_length=200)
    url: str | None = Field(default=None, min_length=20, max_length=2000)
    selected_sheets: list[str] | None = Field(default=None, min_length=1, max_length=12)
    profile: Literal['team_finance_v1'] | None = None
    private: Literal[True] | None = None
    legacy_import_id: str | None = Field(default=None, max_length=100)
    account_mapping: dict[str, str] | None = Field(default=None, max_length=30)
    schedule: Schedule | None = None
    enabled: bool | None = None

    @model_validator(mode='after')
    def values(self):
        if any(getattr(self,key) is None for key in self.model_fields_set-{'legacy_import_id'}):
            raise ValueError('Пустое значение настройки недопустимо')
        return self


class Sync(Strict):
    version: int = Field(ge=1, strict=True)
    request_key: UUID = Field(default_factory=uuid4)


class Apply(Strict):
    source_version: int = Field(ge=1, strict=True)
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    selected_rows: list[str] = Field(default_factory=list, max_length=20000)
    activate: bool = False
    request_key: UUID

    @model_validator(mode='after')
    def unique_rows(self):
        if len(set(self.selected_rows)) != len(self.selected_rows): raise ValueError('Строки не должны повторяться')
        return self


def persist(db, operation):
    try:
        result = operation(); db.commit(); return result
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Источник или задание уже изменены; обновите результат') from None


def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'


@router.get('')
def sources(response: Response, user=Depends(require('finance.read')), db=Depends(db_session)):
    no_cache(response); return service.list_sources(db, user)


@router.post('', status_code=201)
def create(body: Create, response: Response, user=Depends(require('finance.write')), db=Depends(db_session)):
    no_cache(response); return persist(db, lambda: service.configure(db, user, body))


@router.patch('/{identity}')
def patch(identity: str, body: Patch, response: Response, user=Depends(require('finance.write')), db=Depends(db_session)):
    no_cache(response); return persist(db, lambda: service.configure(db, user, body, identity))


@router.post('/{identity}/sync', status_code=202)
def sync(identity: str, body: Sync, response: Response, user=Depends(require('finance.write')), db=Depends(db_session)):
    no_cache(response); return persist(db, lambda: service.request_sync(db, user, identity, body))


@router.get('/{identity}/runs')
def runs(identity: str, response: Response, user=Depends(require('finance.read')), db=Depends(db_session)):
    no_cache(response); return service.list_runs(db, user, identity)


@router.get('/runs/{identity}/preview')
def preview(identity: str, response: Response, user=Depends(require('finance.read')), db=Depends(db_session)):
    no_cache(response); return service.preview(db, user, identity)


@router.post('/runs/{identity}/apply')
def apply(identity: str, body: Apply, response: Response, user=Depends(require('finance.write')), db=Depends(db_session)):
    no_cache(response); return persist(db, lambda: review.apply(db, user, identity, body))
