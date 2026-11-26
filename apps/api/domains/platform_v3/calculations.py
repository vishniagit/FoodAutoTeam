from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, model_validator

from ...security import actor, db_session, require
from ...services import calc_settings, display_settings
from .ops_common import private_response

router = APIRouter(prefix='/settings/calculations', tags=['platform-settings'],
                   dependencies=[Depends(private_response)])
Value = StrictStr | StrictInt | StrictBool | None
Marketplace = Literal['wb', 'ozon', 'ym']
LIMIT = len(calc_settings.PARAMETERS) * 4


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class CalcUse(BaseModel):
    label: str
    href: str


class CalcOverride(BaseModel):
    value: Value
    changed: bool
    changed_by: str | None
    changed_at: datetime | None


class CalcParameter(CalcOverride):
    key: str
    label: str
    unit: str
    kind: calc_settings.Kind
    default: Value
    minimum: str
    maximum: str
    step: str
    description: str
    screen: str
    options: list[str]
    uses: list[CalcUse]
    scopes: list[Literal['marketplace']]
    marketplaces: dict[Marketplace, CalcOverride]


class CalcSection(BaseModel):
    key: str
    label: str
    parameters: list[CalcParameter]


class CalcHistoryItem(BaseModel):
    id: str
    at: datetime
    actor: str
    key: str
    scope: calc_settings.Scope
    before: Value
    after: Value
    version: int
    before_override: bool | None = None
    after_override: bool | None = None


class CalcSettingsView(BaseModel):
    version: int
    can_write: bool
    sections: list[CalcSection]
    history: list[CalcHistoryItem]


class CalcScopedChange(Input):
    scope: Marketplace
    key: str
    value: Value = None
    reset: bool = False

    @model_validator(mode='after')
    def action(self):
        if self.reset == ('value' in self.model_fields_set):
            raise ValueError('Укажите новое значение или сброс')
        return self


class CalcBatch(Input):
    version: StrictInt = Field(ge=0)
    changes: dict[str, Value] = Field(default_factory=dict, max_length=LIMIT)
    scoped: list[CalcScopedChange] = Field(default_factory=list, max_length=LIMIT)

    @model_validator(mode='after')
    def non_empty(self):
        if not self.changes and not self.scoped:
            raise ValueError('Выберите параметры для сохранения')
        return self


class CalcReset(Input):
    version: StrictInt = Field(ge=0)
    keys: list[str] = Field(min_length=1, max_length=LIMIT)


class CalcEntry(Input):
    key: str
    scope: calc_settings.Scope
    value: Value


class CalcBackup(Input):
    format: Literal['slimteam.parameters.v1']
    entries: list[CalcEntry] = Field(min_length=1, max_length=LIMIT)


class CalcDifference(BaseModel):
    key: str
    scope: calc_settings.Scope
    before: Value
    after: Value
    reset: bool
    before_override: bool
    after_override: bool


class CalcImportView(BaseModel):
    version: int
    differences: list[CalcDifference]


class DisplayParameter(BaseModel):
    key: str
    label: str
    options: list[str]
    company: str
    personal: str | None
    value: str


class DisplayView(BaseModel):
    parameters: list[DisplayParameter]


class DisplayInput(Input):
    changes: dict[str, StrictStr | None] = Field(min_length=1, max_length=5)


def calc_writer(user=Depends(require('calc_settings.write'))):
    if not calc_settings.can_write(user):
        raise HTTPException(403, 'Изменять параметры могут руководитель и администратор')
    return user


@router.get('', response_model=CalcSettingsView)
def calculation_settings(user=Depends(actor), db=Depends(db_session)):
    return calc_settings.present(db, user)


@router.put('', response_model=CalcSettingsView, responses={409: {'description': 'Параметры изменились'}})
def save_calculation_settings(body: CalcBatch, user=Depends(calc_writer), db=Depends(db_session)):
    return calc_settings.update(db, user, body.version, body.changes, scoped_changes=[row.model_dump() for row in body.scoped])


@router.post('/reset', response_model=CalcSettingsView, responses={409: {'description': 'Параметры изменились'}})
def reset_calculation_settings(body: CalcReset, user=Depends(calc_writer), db=Depends(db_session)):
    return calc_settings.update(db, user, body.version, {}, reset=body.keys)


@router.get('/export', response_model=CalcBackup)
def export_calculation_settings(user=Depends(actor), db=Depends(db_session)):
    return calc_settings.export_values(db, user['tenant_id'])


@router.post('/import/preview', response_model=CalcImportView)
def preview_calculation_import(body: CalcBackup, user=Depends(calc_writer), db=Depends(db_session)):
    return calc_settings.preview_import(db, user['tenant_id'], [row.model_dump() for row in body.entries])


@router.get('/display', response_model=DisplayView)
def get_display_settings(user=Depends(actor), db=Depends(db_session)):
    return display_settings.present(db, user)


@router.put('/display', response_model=DisplayView)
def save_display_settings(body: DisplayInput, user=Depends(actor), db=Depends(db_session)):
    return display_settings.update(db, user, body.changes)
