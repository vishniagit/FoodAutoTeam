from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

from ...security import actor, db_session, require
from ...services import calc_settings
from .ops_common import private_response

router = APIRouter(prefix='/settings/calculations', tags=['platform-settings'],
                   dependencies=[Depends(private_response)])
Value = StrictStr | StrictInt | StrictBool | None


class CalcParameter(BaseModel):
    key: str
    label: str
    unit: str
    kind: calc_settings.Kind
    default: Value
    value: Value
    minimum: str
    maximum: str
    step: str
    description: str
    screen: str
    options: list[str]
    changed: bool


class CalcSection(BaseModel):
    key: str
    label: str
    parameters: list[CalcParameter]


class CalcHistoryItem(BaseModel):
    id: str
    at: datetime
    actor: str
    key: str
    before: Value
    after: Value
    version: int


class CalcSettingsView(BaseModel):
    version: int
    can_write: bool
    sections: list[CalcSection]
    history: list[CalcHistoryItem]


class CalcBatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: StrictInt = Field(ge=0)
    changes: dict[str, Value] = Field(min_length=1, max_length=80)


class CalcReset(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: StrictInt = Field(ge=0)
    keys: list[str] = Field(min_length=1, max_length=80)


@router.get('', response_model=CalcSettingsView)
def calculation_settings(user=Depends(actor), db=Depends(db_session)):
    return calc_settings.present(db, user)


@router.put('', response_model=CalcSettingsView, responses={409: {'description': 'Параметры изменились'}})
def save_calculation_settings(body: CalcBatch, user=Depends(require('calc_settings.write')), db=Depends(db_session)):
    return calc_settings.update(db, user, body.version, body.changes)


@router.post('/reset', response_model=CalcSettingsView, responses={409: {'description': 'Параметры изменились'}})
def reset_calculation_settings(body: CalcReset, user=Depends(require('calc_settings.write')), db=Depends(db_session)):
    return calc_settings.update(db, user, body.version, {}, reset=body.keys)
