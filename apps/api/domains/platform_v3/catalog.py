"""P15 views over existing catalog commands and their authorization policies."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from ...security import db_session, require
from ...services import platform_catalog as service, sku_lifecycle
from .. import catalog as core, workspace_v2, food_specs, sku_attributes, product_documents, sku_matrix, quality_expiry, import_defects, core_field_provenance
from . import catalog_schemas as s
from .product_schemas import Export

router = APIRouter(prefix='/products/catalog', tags=['platform-catalog'])


@router.get('/choices', response_model=s.Choices)
def choices(q: str = Query('', max_length=120), offset: int = Query(0, ge=0, le=100000), user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.choices(db, user, q, offset)


@router.get('/offers', response_model=s.Offers)
def offers(q: str = Query('', max_length=120), offset: int = Query(0, ge=0, le=100000),
           state: Literal['all', 'unlinked', 'linked'] = 'all',
           provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all',
           user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.offers(db, user, q, offset, state, provider)


@router.put('/offers/mapping')
def mapping(body: s.BatchMapping, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return service.map_batch(db, user, body)


@router.post('/offers/{identity}/unlink')
def unlink(identity: str, body: s.Unlink, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return service.unlink(db, user, identity, body.version)


@router.post('/offers/unlink')
def unlink_batch(body: s.BatchUnlink, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return service.unlink_batch(db, user, body)


@router.post('/offers/{identity}/create', response_model=s.Choice, status_code=201)
def create_offer(identity: str, body: s.CreateOffer, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return service.create_from_offer(db, user, identity, body)


@router.get('/offers/{identity}/history', response_model=s.History)
def offer_history(identity: str, user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.history(db, user, identity)


@router.get('/items/{identity}/data', response_model=s.CatalogData)
def data(identity: str, response: Response, user=Depends(require('catalog.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return service.data(db, user, identity)


@router.patch('/items/{identity}/data')
def edit(identity: str, body: workspace_v2.ProductEdit, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return workspace_v2.edit_product(identity, body, user, db)


@router.post('/items/{identity}/status')
def status(identity: str, body: s.Unlink, user=Depends(require('catalog.write')), db=Depends(db_session)):
    sku = food_specs.owned_sku(db, identity, user['tenant_id'])
    if sku.status == 'paused':
        if sku.version != body.version: raise HTTPException(409, 'Карточка изменилась')
        sku_lifecycle.change(db, user, [sku.id], 'active')
        db.commit(); db.refresh(sku)
        return core.product_dict(sku, user)
    return (core.restore if sku.status == 'archived' else core.archive)(identity, core.Archive(version=body.version), user, db)


class StatusChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ids: list[str] = Field(min_length=1, max_length=200)
    status: Literal['active', 'paused', 'archived']
    reason: str | None = Field(None, max_length=30)
    note: str | None = Field(None, max_length=500)
    resume_on: date | None = None


class StatusReason(BaseModel):
    id: str
    label: str
    action: Literal['paused', 'archived'] | None
    resume_days: int | None
    hidden: bool
    system: bool


class ChoiceLabel(BaseModel):
    id: str
    label: str


class StatusReasons(BaseModel):
    reasons: list[StatusReason]
    statuses: list[ChoiceLabel]


@router.get('/status-reasons', response_model=StatusReasons)
def status_reasons(include_hidden: bool = False, user=Depends(require('catalog.read')), db=Depends(db_session)):
    if include_hidden:
        from .calculations import calc_writer
        calc_writer(user)
    entries = sku_lifecycle.reasons(db, user['tenant_id']).values()
    return {'reasons': [entry for entry in entries if include_hidden or not entry['hidden']],
            'statuses': [{'id': k, 'label': v} for k, v in sku_lifecycle.LABELS.items()]}


@router.post('/status')
def change_status(body: StatusChange, user=Depends(require('catalog.write')), db=Depends(db_session)):
    """Switch products off (pause / archive with a reason) or back on, in bulk."""
    resume_on = body.resume_on
    if body.status == 'paused' and 'resume_on' not in body.model_fields_set:
        from datetime import timedelta
        rule = sku_lifecycle.reasons(db, user['tenant_id']).get(body.reason, {})
        if rule.get('resume_days') is not None:
            resume_on = sku_lifecycle.today() + timedelta(days=rule['resume_days'])
    result = sku_lifecycle.change(db, user, body.ids, body.status, body.reason, body.note, resume_on)
    db.commit()
    return result


@router.get('/items/{identity}/status-history')
def status_history(identity: str, user=Depends(require('catalog.read')), db=Depends(db_session)):
    sku = food_specs.owned_sku(db, identity, user['tenant_id'])
    return {'current': sku_lifecycle.state(sku), 'items': sku_lifecycle.history(db, user['tenant_id'], sku.id)}


@router.get('/switch-off-candidates')
def switch_off_candidates(days: int | None = Query(None, ge=1, le=365), user=Depends(require('catalog.read')), db=Depends(db_session)):
    """«Кандидаты на вывод»: no sales for N days and no stock; paused products due back."""
    return sku_lifecycle.candidates(db, user['tenant_id'], days)


@router.put('/items/{identity}/spec', response_model=food_specs.SpecInput)
def spec(identity: str, body: food_specs.SpecInput, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return {k: v for k, v in food_specs.write_spec(identity, body, user, db).items() if k in food_specs.SpecInput.model_fields}


@router.put('/items/{identity}/attributes/{key}')
def attribute(identity: str, key: str, body: sku_attributes.service.Input, response: Response, user=Depends(require('catalog.read')), db=Depends(db_session)):
    return sku_attributes.save(identity, key, body, response, user, db)


@router.get('/items/{identity}/attributes/{key}/history')
def attribute_history(identity: str, key: str, response: Response, limit: int = Query(25, ge=1, le=100), cursor: str | None = None, user=Depends(require('catalog.read')), db=Depends(db_session)):
    return sku_attributes.history(identity, key, response, limit, cursor, user, db)


@router.put('/items/{identity}/provenance/{key}')
def provenance(identity: str, key: str, body: core_field_provenance.service.Input, response: Response, user=Depends(require('catalog.read')), db=Depends(db_session)):
    return core_field_provenance.save(identity, key, body, response, user, db)


@router.get('/documents', response_model=s.Documents)
def documents(sku: str | None = None, expiring: bool = False, offset: int = Query(0, ge=0, le=100000), user=Depends(require('compliance.read')), db=Depends(db_session)):
    return service.documents(db, user, sku, expiring, offset)


@router.post('/documents', status_code=201)
def create_document(body: product_documents.DocumentInput, user=Depends(require('compliance.write')), db=Depends(db_session)):
    return product_documents.save(db, user, body)


@router.put('/documents/{identity}')
def edit_document(identity: str, body: product_documents.DocumentInput, user=Depends(require('compliance.write')), db=Depends(db_session)):
    return product_documents.save(db, user, body, identity)


@router.get('/documents/{identity}/history', response_model=s.DocumentHistory)
def document_history(identity: str, user=Depends(require('compliance.read')), db=Depends(db_session)):
    return product_documents.history(identity, user, db)


@router.get('/expiry', response_model=s.Expiry)
def expiry(response: Response, user=Depends(require('compliance.read')), db=Depends(db_session)):
    from fastapi.encoders import jsonable_encoder
    return jsonable_encoder(quality_expiry.read_preview(response, 500, user, db))


@router.put('/expiry/policy')
def expiry_policy(body: quality_expiry.PolicyInput, user=Depends(require('automation.write')), db=Depends(db_session)):
    return quality_expiry.save_policy(body, user, db)


@router.post('/expiry/scan')
def expiry_scan(body: quality_expiry.RunInput, user=Depends(require('automation.write')), db=Depends(db_session)):
    return quality_expiry.run_scan(body, user, db)


@router.get('/import/template', response_model=Export)
def template(user=Depends(require('catalog.write'))):
    import base64
    from ...services.product_template import workbook_bytes
    return {'filename': 'sku-matrix-template.xlsx', 'content_base64': base64.b64encode(workbook_bytes()).decode()}


@router.get('/import/columns', response_model=s.CatalogTemplate)
def columns(user=Depends(require('catalog.write'))):
    from ...services.product_template import COLUMNS
    return {'columns': [{'key': key, 'label': label} for key, label, _ in COLUMNS]}


@router.get('/import/accounts', response_model=list[s.CatalogAccount])
def accounts(response: Response, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return sku_matrix.available_accounts(response, user, db)


@router.post('/import/inspect', response_model=s.ImportInspect)
def inspect(body: sku_matrix.Inspect, response: Response, user=Depends(require('catalog.write'))):
    return sku_matrix.inspect_file(body, response, user)


@router.post('/import/preview', response_model=s.ImportPreview)
def preview(body: sku_matrix.Preview, response: Response, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return sku_matrix.preview(body, response, user, db)


@router.post('/import/apply', response_model=s.CatalogImportResult)
def apply(body: sku_matrix.Apply, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return sku_matrix.apply(body, user, db)


@router.get('/import/history', response_model=s.ImportHistory)
def import_history(offset: int = Query(0, ge=0, le=100000), user=Depends(require('catalog.write')), db=Depends(db_session)):
    return service.import_history(db, user, offset)


@router.get('/import/defects', response_model=s.Defects)
def defects(response: Response, limit: int = Query(25, ge=1, le=100), cursor: str | None = None, user=Depends(require('quality.read')), db=Depends(db_session)):
    return import_defects.list_defects(response, limit, cursor, None, None, None, user, db)


@router.post('/import/defects')
def record_defects(body: import_defects.RecordPreview, response: Response, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return import_defects.record(body, response, user, db)


@router.patch('/import/defects/{identity}')
def decide_defect(identity: str, body: import_defects.Decision, response: Response, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return import_defects.decide(identity, body, response, user, db)


@router.post('/export', response_model=Export)
def export(body: s.ExtendedExport, user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.extended_export(db, user, body).json()
