"""Finance workspace for source review and dated, replayable calculations."""
from datetime import date
from collections import Counter
import json
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from ..calculation_models import CalculationImport as Batch, CalculationSourceRow as Row, CalculationRecord as Record
from ..calculation_schemas import CalculationCostInput, CalculationRecordInput, BudgetInput, BudgetRecordInput, ForecastInput, ForecastRecordInput, CalculationOrderInput, BulkCostInput, UnitCostPreviewInput, UnitCostApplyInput, UnitCostReviewInput
from ..security import db_session, require
from ..services import calculation_center as service, calculation_import as reader, unit_cost_upload as unit_costs

router = APIRouter(prefix='/calculation-center', tags=['calculation-center'])
PRIVATE_RECORD_KINDS = (
    'sales_action','sales_action_event','b2b_order','b2b_order_event',
    'telegram_report_config','telegram_report_delivery','telegram_report_result',
    'telegram_bot_link','telegram_bot_binding','telegram_bot_draft',
    'telegram_bot_update','telegram_bot_poll','telegram_bot_offset',
)


class ImportInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    source_ref: str = Field(min_length=3, max_length=1000)
    metadata: dict = Field(default_factory=dict)
    rows: list[dict] = Field(min_length=1, max_length=reader.MAX_ROWS)

    @model_validator(mode='after')
    def bounded(self):
        if len(json.dumps(self.model_dump(), ensure_ascii=False).encode()) > 10 * 1024 * 1024:
            raise ValueError('Слишком много данных импорта')
        for row in self.rows:
            if row.get('kind') not in ('cost', 'evidence', 'candidate', 'procurement', 'analytics', 'portfolio', 'launch', 'budget'):
                raise ValueError('Некорректный вид строки')
            if not isinstance(row.get('sheet'), str) or not 1 <= len(row['sheet']) <= 200 or type(row.get('source_line')) is not int or not 1 <= row['source_line'] <= 1000000:
                raise ValueError('Укажите лист и номер исходной строки')
            if any(len(str(row.get(key) or '')) > limit for key, limit in [('name', 2000), ('code', 200), ('cost', 40)]):
                raise ValueError('Слишком длинное значение строки')
        return self


class ResolutionInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    version: int = Field(ge=1, strict=True)
    action: Literal['link', 'reject'] = 'link'
    sku_id: str | None = Field(default=None, max_length=64)
    note: str = Field(min_length=3, max_length=1000)

    @model_validator(mode='after')
    def identity(self):
        if self.action == 'link' and not self.sku_id: raise ValueError('Выберите товар для подтверждения связи')
        return self


class CandidateInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    version: int = Field(ge=1, strict=True)
    note: str = Field(min_length=3, max_length=1000)


class PreviewInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['economics', 'procurement', 'launch']
    inputs: dict


def commit(db):
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Данные уже сохранены или изменились. Обновите результат перед повтором') from None


@router.get('')
def overview(as_of: date | None = None, user=Depends(require('finance.read')), db=Depends(db_session)):
    return service.overview(db, user, as_of or service.business_today(db, user['tenant_id']))


@router.post('/read-file')
async def read_file(request: Request, filename: str = Query(min_length=1, max_length=200),
                    user=Depends(require('finance.write'))):
    service.whole_workspace(user)
    try:
        book = reader.read_file(await request.body(), filename)
        normalized = reader.normalize(book)
    except (ValueError, UnicodeError) as exc: raise HTTPException(422, str(exc)) from None
    return {'name': filename, 'rows': normalized, 'metadata': {'sheets': len(book['sheets']), 'reader': 'xlsx-csv-v1', 'formulas_evaluated': False}}


@router.post('/imports/preview')
def preview_import(body: ImportInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    return service.import_preview(db, user, body)


@router.post('/imports', status_code=201)
def save_import(body: ImportInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = service.import_save(db, user, body)
    commit(db)
    return result


@router.get('/imports')
def imports(user=Depends(require('finance.read')), db=Depends(db_session)):
    service.whole_workspace(user)
    return {'items': [{'id': row.id, 'name': row.name, 'source_ref': row.source_ref, 'fingerprint': row.fingerprint,
                       'metadata': row.metadata_snapshot, 'created_at': row.created_at, 'created_by': row.created_by}
                      for row in db.scalars(select(Batch).where(Batch.tenant_id == user['tenant_id']).order_by(Batch.created_at.desc()).limit(100))]}


@router.get('/rows')
def source_rows(import_id: str | None = Query(None, max_length=64), kind: str | None = Query(None, max_length=30),
                status: str | None = Query(None, max_length=30), sku_id: str | None = Query(None, max_length=64),
                unmatched: bool = False, unmatched_codes: bool = False,
                q: str = Query('', max_length=200), offset: int = Query(0, ge=0, le=100000), limit: int = Query(50, ge=1, le=100),
                user=Depends(require('finance.read')), db=Depends(db_session)):
    service.whole_workspace(user)
    conditions = [Row.tenant_id == user['tenant_id'], *service.source_privacy_conditions(db, user)]
    for column, value in [(Row.import_id, import_id), (Row.kind, kind), (Row.status, status), (Row.sku_id, sku_id)]:
        if value: conditions.append(column == value)
    if unmatched: conditions.append(Row.sku_id.is_(None))
    if unmatched_codes: conditions.extend([Row.sku_id.is_(None), Row.payload['code'].as_string() != ''])
    if q:
        # Search scalar display values, never inject user text into SQL.
        conditions.append(Row.payload['name'].as_string().icontains(q, autoescape=True) | Row.payload['code'].as_string().icontains(q, autoescape=True))
    count = db.scalar(select(func.count()).select_from(Row).where(*conditions))
    rows = list(db.scalars(select(Row).where(*conditions).order_by(Row.import_id, Row.position).offset(offset).limit(limit)))
    issues = Counter(issue for values in db.scalars(select(Row.issues).where(*conditions)) for issue in set(values or []))
    return {'total': count, 'offset': offset, 'limit': limit, 'issues_summary': [{'issue': issue, 'count': number} for issue, number in sorted(issues.items())], 'items': [{'id': r.id, 'import_id': r.import_id, 'kind': r.kind,
            'sheet': r.sheet, 'source_line': r.source_line, 'payload': r.payload, 'issues': r.issues, 'sku_id': r.sku_id,
            'status': r.status, 'version': r.version, 'resolution': r.resolution} for r in rows]}


@router.post('/rows/{identity}/resolve')
def resolve(identity: str, body: ResolutionInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = service.resolve(db, user, identity, body)
    commit(db)
    return result


@router.get('/cost-candidates')
def cost_candidates(as_of: date | None = None, user=Depends(require('finance.read')), db=Depends(db_session)):
    return service.cost_candidates(db, user, as_of or service.business_today(db, user['tenant_id']))


@router.post('/costs/confirm-bulk', status_code=201)
def confirm_bulk(body: BulkCostInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = service.save_bulk_costs(db, user, body)
    commit(db)
    return result


@router.post('/unit-costs/read-file')
async def read_unit_costs(request: Request, filename: str = Query(min_length=1, max_length=200),
                          user=Depends(require('finance.write')), db=Depends(db_session)):
    service.whole_workspace(user)
    from ..services.unit_cost_review import reconcile
    try:
        book = reader.read_file(await request.body(), filename)
        sheets = unit_costs.detect(book)
        review = reconcile(db, user, book, sheets)
    except (ValueError, UnicodeError) as exc: raise HTTPException(422, str(exc)) from None
    return {'name': filename, 'sheets': sheets, 'review': review}


@router.post('/unit-costs/preview')
def preview_unit_costs(body: UnitCostPreviewInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    return unit_costs.preview(db, user, body)


@router.post('/unit-costs', status_code=201)
def apply_unit_costs(body: UnitCostApplyInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = unit_costs.apply(db, user, body)
    commit(db)
    return result


@router.post('/unit-costs/review', status_code=201)
def review_unit_costs(body: UnitCostReviewInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = unit_costs.review(db, user, body)
    commit(db)
    return result


@router.get('/rows/{identity}/comparison')
def comparison(identity: str, sku_id: str = Query(min_length=1, max_length=64), user=Depends(require('finance.read')), db=Depends(db_session)):
    return service.identity_comparison(db, user, identity, sku_id)


@router.get('/rows/{identity}')
def source_row(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    row = service.owned_row(db, user, identity)
    batch = db.scalar(select(Batch).where(Batch.tenant_id == user['tenant_id'], Batch.id == row.import_id))
    return {'id': row.id, 'import_id': row.import_id, 'kind': row.kind, 'sheet': row.sheet, 'source_line': row.source_line,
            'payload': row.payload, 'issues': row.issues, 'sku_id': row.sku_id, 'status': row.status, 'version': row.version,
            'resolution': row.resolution, 'source_ref': batch.source_ref if batch else '', 'source_metadata': batch.metadata_snapshot if batch else {}}


@router.post('/rows/{identity}/development', status_code=201)
def promote(identity: str, body: CandidateInput, user=Depends(require('ideas.write')), db=Depends(db_session)):
    result = service.promote_candidate(db, user, identity, body)
    commit(db)
    return result


@router.get('/products/{sku_id}/costs')
def cost_history(sku_id: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    service.product(db, user, sku_id)
    return {'items': [service.cost_dict(row) for row in reversed(service.costs_for(db, user['tenant_id'], [sku_id]))]}


@router.post('/products/{sku_id}/costs', status_code=201)
def save_cost(sku_id: str, body: CalculationCostInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = service.save_cost(db, user, sku_id, body)
    commit(db)
    return result


@router.post('/products/{sku_id}/cost-impact')
def cost_impact(sku_id: str, body: CalculationCostInput, response: Response,
                user=Depends(require('finance.read')), db=Depends(db_session)):
    from ..services import cost_impact
    response.headers['Cache-Control'] = 'no-store'
    return cost_impact.preview(db, user, sku_id, body)


@router.post('/products/{sku_id}/preview')
def preview(sku_id: str, body: PreviewInput, user=Depends(require('finance.read')), db=Depends(db_session)):
    return service.preview(db, user, sku_id, body.kind, body.inputs)


@router.post('/products/{sku_id}/records', status_code=201)
def save_record(sku_id: str, body: CalculationRecordInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = service.save_record(db, user, sku_id, body)
    commit(db)
    return result


@router.get('/products/{sku_id}/records')
def records(sku_id: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    service.product(db, user, sku_id)
    return {'items': [{'id': row.id, 'kind': row.kind, 'fingerprint': row.fingerprint, 'snapshot': row.snapshot,
                       'created_at': row.created_at} for row in db.scalars(select(Record).where(Record.tenant_id == user['tenant_id'],
                       Record.sku_id == sku_id, Record.kind.not_in(PRIVATE_RECORD_KINDS)).order_by(Record.created_at.desc()).limit(50))]}


@router.get('/products/{sku_id}/facts')
def facts(sku_id: str, channel: Literal['wb', 'ozon'], as_of: date | None = None,
          user=Depends(require('finance.read')), db=Depends(db_session)):
    return service.facts(db, user, sku_id, as_of or service.business_today(db, user['tenant_id']), channel)


@router.get('/records/{identity}/export')
def export_record(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    row = db.scalar(select(Record).where(Record.tenant_id == user['tenant_id'], Record.id == identity))
    if row is None: raise HTTPException(404, 'Расчёт не найден')
    if row.kind in PRIVATE_RECORD_KINDS:
        raise HTTPException(404, 'Используйте раздел, которому принадлежит запись')
    if row.sku_id: service.product(db, user, row.sku_id)
    else: service.whole_workspace(user)
    if service.digest(row.snapshot) != row.fingerprint: raise HTTPException(409, 'Целостность снимка нарушена')
    return Response(json.dumps({'id': row.id, 'fingerprint': row.fingerprint, 'snapshot': row.snapshot}, ensure_ascii=False, indent=2),
                    media_type='application/json', headers={'Content-Disposition': f'attachment; filename="calculation-{row.id}.json"'})


@router.post('/budget/preview')
def budget_preview(body: BudgetInput, user=Depends(require('finance.read')), db=Depends(db_session)):
    return service.budget_preview(db, user, body)


@router.post('/budget/records', status_code=201)
def save_budget(body: BudgetRecordInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = service.save_budget(db, user, body)
    commit(db)
    return result


@router.get('/budget/records')
def budget_records(user=Depends(require('finance.read')), db=Depends(db_session)):
    service.whole_workspace(user)
    return {'items': [{'id': row.id, 'snapshot': row.snapshot, 'created_at': row.created_at}
                     for row in db.scalars(select(Record).where(Record.tenant_id == user['tenant_id'], Record.kind == 'budget')
                     .order_by(Record.created_at.desc()).limit(50))]}


@router.post('/products/{sku_id}/forecast/preview')
def forecast_preview(sku_id: str, body: ForecastInput, user=Depends(require('finance.read')), db=Depends(db_session)):
    return service.forecast_preview(db, user, sku_id, body)


@router.post('/products/{sku_id}/forecast/records', status_code=201)
def save_forecast(sku_id: str, body: ForecastRecordInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = service.save_forecast(db, user, sku_id, body)
    commit(db)
    return result


@router.post('/records/{identity}/order', status_code=201)
def draft_order(identity: str, body: CalculationOrderInput, user=Depends(require('procurement.order.write')), db=Depends(db_session)):
    result = service.order_from_record(db, user, identity, body)
    commit(db)
    return result
