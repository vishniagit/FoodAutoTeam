"""Personal chart presentation and export of the caller's displayed data. No collectors."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from fastapi import APIRouter, Depends, Path
from ...security import actor, db_session
from ...services import platform_charts as service
from .product_schemas import Export

router = APIRouter(prefix='/charts', tags=['platform-charts'])
ChartId = Annotated[str, Path(min_length=1, max_length=160, pattern=r'^[A-Za-z0-9_.:-]+$')]


class ChartPreferences(BaseModel):
    model_config = ConfigDict(extra='forbid')
    view: Literal['line', 'area', 'bar', 'stacked', 'percent', 'waterfall', 'table'] = 'line'
    metric: str = Field('', max_length=120)
    period: str = Field('loaded', max_length=40)
    # 'off' hides a comparison the section asks for (sales summary); compare_by
    # compares the total with the total or each series with its own past.
    compare: Literal['none', 'previous', 'off'] = 'none'
    compare_by: Literal['total', 'series'] = 'total'
    grain: Literal['day', 'week', 'month'] = 'day'
    hidden: list[str] = Field(default_factory=list, max_length=100)
    breakdown: str = Field('original', max_length=120)
    mode: Literal['absolute', 'share', 'change'] = 'absolute'
    zero: bool = True
    top: int = Field(5, ge=1, le=7)

    @field_validator('hidden')
    @classmethod
    def bounded_ids(cls, value):
        if any(len(v) > 160 for v in value):
            raise ValueError('Слишком длинный идентификатор серии')
        return list(dict.fromkeys(value))

    @field_validator('period')
    @classmethod
    def valid_period(cls, value):
        from datetime import date
        import re
        if value == 'loaded' or value in ('7d', '30d', '90d'):
            return value
        try:
            if re.fullmatch(r'\d{4}-\d{2}', value):
                date.fromisoformat(value + '-01')
                return value
            start, end = value.split(':')
            if len(start) == len(end) == 10 and 0 <= (date.fromisoformat(end) - date.fromisoformat(start)).days < 366:
                return value
        except ValueError:
            pass
        raise ValueError('Недопустимый период')


class ChartExportColumn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=200)
    kind: Literal['text', 'date', 'number', 'money', 'percent'] = 'text'


class ChartExport(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    title: str = Field(min_length=1, max_length=200)
    columns: list[ChartExportColumn] = Field(min_length=1, max_length=16)
    rows: list[list[str | float | None]] = Field(max_length=10000)
    conditions: dict[str, str] = Field(default_factory=dict, max_length=20)

    @field_validator('rows')
    @classmethod
    def bounded_rows(cls, rows):
        if any(len(row) > 16 or any(isinstance(v, str) and len(v) > 500 for v in row) for row in rows):
            raise ValueError('Слишком большой набор данных')
        return rows

    @field_validator('conditions')
    @classmethod
    def bounded_conditions(cls, conditions):
        if any(len(k) > 100 or len(v) > 2000 for k, v in conditions.items()):
            raise ValueError('Слишком длинные условия')
        return conditions


@router.get('/preferences/{chart_id}', response_model=ChartPreferences | None)
def preferences(chart_id: ChartId, user=Depends(actor), db=Depends(db_session)):
    return service.preferences(db, user, chart_id)


@router.put('/preferences/{chart_id}', response_model=ChartPreferences)
def save_preferences(chart_id: ChartId, body: ChartPreferences, user=Depends(actor), db=Depends(db_session)):
    return service.save_preferences(db, user, chart_id, body)


@router.post('/export', response_model=Export)
def export(body: ChartExport, user=Depends(actor), db=Depends(db_session)):
    # Does not read any source or accept a document ID. The caller supplies only
    # the cells already visible to them; source ACLs remain at their read endpoint.
    return service.export(db, body, user).json()
