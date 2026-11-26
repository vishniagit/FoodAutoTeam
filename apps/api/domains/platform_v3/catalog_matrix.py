"""Catalog matrix screens and code commands."""
import base64
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...catalog_matrix_models import SKUCodeAlias
from ...security import db_session, require
from ...services import catalog_codes, catalog_matrix as service
from ...services.calculation_center import product
from ...services.sku_matrix import MAX_FILE
from ...services.xlsx_export import MIME
from .. import workspace_v2
from ..master_data import ComponentInput
from .catalog_schemas import Choice

router = APIRouter(tags=['platform-catalog-matrix'])

Provider = Literal['wb', 'ozon', 'ym']
Kind = Literal['product', 'bundle', 'component']
IssueKind = Literal['ok', 'code_differs', 'data_differs', 'card_link', 'missing_sku', 'composition_differs',
                    'ff_code', 'not_in_matrix', 'matrix_error', 'needs_decision', 'warning', 'status_differs']
Code = Annotated[str, StringConstraints(min_length=2, max_length=64, pattern=r'^[\w.-]+$')]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
Hash = Annotated[str, StringConstraints(pattern=r'^[a-f0-9]{64}$')]


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class CodeChange(Input):
    version: int = Field(ge=1)
    code: Code
    reason: Reason


class ReleaseCode(Input):
    code: Code
    reason: Reason


class CodeAlias(BaseModel):
    code: str
    replaced_at: datetime
    replaced_by: str
    source: str


class ProductEvent(BaseModel):
    id: str
    at: datetime
    action: str
    actor: str
    summary: str
    reason: str | None
    source: str | None


class CodeHistory(BaseModel):
    current: Choice
    aliases: list[CodeAlias]
    items: list[ProductEvent]


class MatrixCard(BaseModel):
    id: str
    provider: Provider
    external_sku: str
    article: str
    name: str
    sku_id: str | None
    version: int
    unit_factor: int | None
    packaging: str | None


class MatrixComponent(BaseModel):
    id: str
    code: str
    name: str
    quantity: int


class MatrixSKU(BaseModel):
    id: str
    version: int
    code: str
    name: str
    ean: str | None
    status: str
    status_reason: str | None
    status_note: str | None
    kind: Kind
    aliases: list[str]
    cards: list[MatrixCard]
    components: list[MatrixComponent]
    issues: list[str]
    ff_managed: bool


class MatrixRegistry(BaseModel):
    items: list[MatrixSKU]
    offset: int
    total: int
    has_more: bool


class WorkbookInput(Input):
    xlsx_base64: str = Field(min_length=4, max_length=4 * ((MAX_FILE + 2) // 3))


class MatrixStatusChange(BaseModel):
    matrix_status: str
    current_status: str
    current_label: str
    current_reason: str | None
    current_note: str | None
    target_status: Literal['active', 'paused', 'archived']
    reason: str | None
    note: str | None
    recent_sales: bool
    working_bundles: list[str]


class MatrixIssue(BaseModel):
    id: Hash
    kind: IssueKind
    row: int | None
    code: str | None
    sku_id: str | None
    offer_id: str | None
    provider: Provider | None
    message: str
    can_apply: bool
    default_selected: bool
    href: str | None
    status_change: MatrixStatusChange | None = None
    decision_actions: list[Literal['keep', 'link', 'unlink']]


class MatrixHeaderMatch(BaseModel):
    sheet: Literal['main', 'recipes', 'offers']
    field: str
    header: str
    canonical: str


class MatrixPreview(BaseModel):
    sha256: Hash
    items: list[MatrixIssue]
    header_matches: list[MatrixHeaderMatch] = Field(default_factory=list)


class MatrixApply(Input):
    sha256: Hash
    selections: list[Hash] = Field(min_length=1, max_length=250)
    idempotency_key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=100)]


class MatrixDecision(Input):
    sha256: Hash
    issue_id: Hash
    action: Literal['keep', 'link', 'unlink']
    reason: Reason
    sku_id: str | None = Field(None, max_length=128)
    sku_version: int | None = Field(None, ge=1)
    packaging: Literal['product', 'pack', 'multipack', 'bundle'] = 'product'
    unit_factor: int = Field(1, ge=1, le=10000)

    @model_validator(mode='after')
    def target(self):
        if self.action == 'link' and (not self.sku_id or not self.sku_version):
            raise ValueError('Выберите товар')
        return self


class AppliedItem(BaseModel):
    id: Hash
    row: int
    kind: IssueKind
    sku_id: str | None


class MatrixResult(BaseModel):
    sha256: Hash
    items: list[AppliedItem]
    journal_id: str
    journal_url: str


class MatrixCreate(Input):
    code: Code
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    ean: str | None = Field(None, max_length=32)
    is_component: bool = False


class MatrixData(Input):
    version: int = Field(ge=1)
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    ean: str | None = Field(None, max_length=32)


class MatrixBundle(Input):
    version: int = Field(ge=1)
    components: list[ComponentInput] = Field(max_length=100)


class SavedBundle(BaseModel):
    ok: bool


@router.get('/products/matrix', response_model=MatrixRegistry)
def registry(only_issues: bool = True, provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all',
             kind: Literal['all', 'product', 'bundle', 'component'] = 'all',
             status: Literal['all', 'active', 'paused', 'archived', 'draft'] = 'all',
             q: str = Query('', max_length=120), offset: int = Query(0, ge=0, le=100000),
             user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.registry(db, user, only_issues, provider, kind, status, q, offset)


@router.post('/products/matrix/preview', response_model=MatrixPreview)
def preview(body: WorkbookInput, user=Depends(require('catalog.read')), db=Depends(db_session)):
    try:
        parsed = service.parse(base64.b64decode(body.xlsx_base64, validate=True), service.workbook_config(db, user['tenant_id']))
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    return service.preview(db, user, parsed)


@router.post('/products/matrix/apply', response_model=MatrixResult)
def apply(body: MatrixApply, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return service.apply(db, user, body.sha256, body.selections, body.idempotency_key)


@router.post('/products/matrix/decision', response_model=MatrixPreview)
def decide(body: MatrixDecision, user=Depends(require('catalog.write')), db=Depends(db_session)):
    try:
        return service.decide(db, user, body)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Карточка изменилась. Загрузите файл ещё раз') from None


@router.get('/products/matrix/export', responses={200: {'content': {MIME: {'schema': {'type': 'string', 'format': 'binary'}}}}})
def export(user=Depends(require('catalog.read')), db=Depends(db_session)) -> Response:
    return Response(service.export(db, user), media_type=MIME, headers={
        'Content-Disposition': 'attachment; filename="slimteam-matrix.xlsx"', 'Cache-Control': 'no-store',
    })


@router.post('/products/catalog/items/{id}/code', response_model=Choice)
def change_code(id: str, body: CodeChange, user=Depends(require('catalog.write')), db=Depends(db_session)):
    sku = product(db, user, id)
    try:
        updated = catalog_codes.change_many(db, user, [
            (sku.id, body.version, body.code, body.reason, {'source': 'catalog_code'}),
        ])[sku.id]
        result = choice(updated)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Код уже занят. Обновите данные') from None
    return result


@router.get('/products/catalog/items/{id}/codes', response_model=CodeHistory)
def codes(id: str, user=Depends(require('catalog.read')), db=Depends(db_session)):
    sku = product(db, user, id)
    aliases = db.scalars(select(SKUCodeAlias).where(
        SKUCodeAlias.tenant_id == sku.tenant_id, SKUCodeAlias.sku_id == id).order_by(SKUCodeAlias.replaced_at.desc())).all()
    return {'current': choice(sku), 'aliases': aliases, 'items': catalog_codes.history(db, sku.tenant_id, id)}


@router.post('/products/catalog/items/{id}/codes/release', status_code=204)
def release_code(id: str, body: ReleaseCode, user=Depends(require('catalog.write')), db=Depends(db_session)) -> Response:
    product(db, user, id)
    catalog_codes.release(db, user, id, body.code, body.reason)
    db.commit()
    return Response(status_code=204)


@router.post('/products/matrix/items', response_model=Choice, status_code=201)
def create_item(body: MatrixCreate, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return service.create_product(db, user, body.code, body.name, body.ean, body.is_component)


@router.patch('/products/matrix/items/{id}/data', response_model=Choice)
def edit_data(id: str, body: MatrixData, user=Depends(require('catalog.write')), db=Depends(db_session)):
    sku = product(db, user, id)
    data = workspace_v2.ProductEdit.model_construct(version=body.version, name=body.name,
        **({'ean': body.ean} if body.ean != sku.ean else {}))
    workspace_v2.update_product_data(id, data, user, db, commit=False, matrix_edit=True,
                                    audit_context={'source': 'catalog_matrix_editor'})
    result = choice(sku)
    catalog_codes.commit(db)
    return result


@router.put('/products/matrix/items/{id}/bundle', response_model=SavedBundle)
def edit_bundle(id: str, body: MatrixBundle, user=Depends(require('catalog.write')), db=Depends(db_session)):
    product(db, user, id)
    for component in body.components:
        product(db, user, component.component_id)
    return workspace_v2.update_product_bundle(id, workspace_v2.BundleEdit(version=body.version,
        components=[component.model_dump() for component in body.components]),
        user, db, audit_context={'source': 'catalog_matrix_editor'})


def choice(sku):
    return {name: getattr(sku, name) for name in ('id', 'code', 'name', 'version')}

