from typing import Literal
import re
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import load_only
from sqlalchemy.exc import IntegrityError
from ..services import product_policy_defaults
from ..models import SKU
from ..workspace_models import ImportBatch, IntegrationAccount, ProductLink
from ..security import db_session, require, permissions
from ..services.audit import log
from ..services.operations import emit
from ..services.sku_matrix import digest, workbook, normalized_name
from .catalog import ProductInput
from .master_data import LinkInput

router = APIRouter(prefix='/sku-matrix', tags=['sku-matrix'])
STREAM = 'catalog:xlsx-staging'


class LinkColumn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    system: Literal['onec', 'wb', 'ozon']
    account_id: str = Field(min_length=1, max_length=100)
    column: str = Field(min_length=1, max_length=200)


class Preview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    xlsx_base64: str = Field(min_length=1, max_length=6990508)
    sheet_name: str = Field(min_length=1, max_length=200)
    header_row: StrictInt = Field(default=1, ge=1, le=1000)
    mapping: dict[str, str] = Field(max_length=40)
    links: list[LinkColumn] = Field(default_factory=list, max_length=10)


class Inspect(BaseModel):
    model_config = ConfigDict(extra='forbid')
    xlsx_base64: str = Field(min_length=1, max_length=6990508)
    sheet_name: str | None = Field(default=None, min_length=1, max_length=200)
    header_row: StrictInt = Field(default=1, ge=1, le=1000)


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    row: StrictInt = Field(ge=1, le=100000)
    mode: Literal['existing', 'create', 'skip', 'update']
    sku_id: str | None = Field(default=None, max_length=100)
    sku_version: StrictInt | None = Field(default=None, ge=1)
    reason: str = Field(min_length=3, max_length=2000)


class Apply(Preview):
    source_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    catalog_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    selections: list[Selection] = Field(min_length=1, max_length=500)
    idempotency_key: str = Field(min_length=3, max_length=100)


def read_sources(db, user, body, lock=False):
    def bounded(model, size):
        columns = {SKU: (SKU.id, SKU.tenant_id, SKU.code, SKU.name, SKU.ean, SKU.brand, SKU.version, SKU.category, SKU.stock, SKU.channels, SKU.status),
                   ProductLink: (ProductLink.id, ProductLink.sku_id, ProductLink.system, ProductLink.account, ProductLink.external_id, ProductLink.status)}
        if 'finance.read' in permissions(user): columns[SKU] += (SKU.price, SKU.cost)
        query = select(model).options(load_only(*columns[model], raiseload=True)).where(model.tenant_id == user['tenant_id']).order_by(model.id).limit(size + 1)
        if lock: query = query.with_for_update().execution_options(populate_existing=True)
        records = db.scalars(query).all()
        if len(records) > size: raise HTTPException(422, 'Размер справочника превышает предел этого предпросмотра')
        return records
    skus, links = bounded(SKU, 10000), bounded(ProductLink, 20000)
    accounts = {}
    for column in body.links:
        query = select(IntegrationAccount).options(load_only(IntegrationAccount.id, IntegrationAccount.system, IntegrationAccount.name, IntegrationAccount.status, IntegrationAccount.updated_at, raiseload=True)).where(IntegrationAccount.tenant_id == user['tenant_id'], IntegrationAccount.id == column.account_id)
        if lock: query = query.with_for_update().execution_options(populate_existing=True)
        row = db.scalar(query)
        if not row: raise HTTPException(404, 'Кабинет не найден в вашей организации')
        if row.system != column.system or row.status in {'blocked', 'disabled'}:
            raise HTTPException(422, 'Кабинет не подходит для выбранной системы')
        accounts[row.id] = row
    snapshot = {'skus': [{key: getattr(row, key) for key in ('id', 'code', 'name', 'ean', 'brand', 'version')} for row in skus],
        'links': [{key: getattr(row, key) for key in ('id', 'sku_id', 'system', 'account', 'external_id', 'status')} for row in links],
        'accounts': [{key: getattr(row, key) for key in ('id', 'system', 'status', 'updated_at')} for row in sorted(accounts.values(), key=lambda row: row.id)]}
    return skus, links, accounts, digest(snapshot)


def preview_data(db, user, body, lock=False):
    try: parsed = workbook(body.xlsx_base64, body.sheet_name, body.header_row)
    except ValueError as error: raise HTTPException(422, str(error)) from None
    headers = {name: col for col, name in parsed['headers'].items()}
    if not {'code', 'ean', 'name'} & body.mapping.keys() or not set(body.mapping.values()) <= headers.keys():
        raise HTTPException(422, 'Укажите явные колонки сопоставления из заголовков листа')
    from ..services.matrix_extended import EXTRA_FIELDS
    if set(body.mapping) - ({'code','name','category','brand','ean','price','cost','stock'} | EXTRA_FIELDS):
        raise HTTPException(422, 'Неизвестная колонка товара')
    if any(link.column not in headers for link in body.links) or len({(link.system, link.account_id) for link in body.links}) != len(body.links):
        raise HTTPException(422, 'Колонки связей должны существовать; один кабинет указывается один раз')
    skus, existing_links, accounts, catalog_hash = read_sources(db, user, body, lock)
    catalog_hash = digest({'sources': catalog_hash, 'source_sha256': parsed['source_sha256'],
        'sheet_name': body.sheet_name, 'header_row': body.header_row, 'mapping': body.mapping,
        'links': [column.model_dump() for column in body.links]})
    from ..services.matrix_extended import source_hash
    catalog_hash = source_hash(db, user, body, catalog_hash)
    from ..services.catalog_codes import resolver
    current, previous = resolver(db, user['tenant_id'], skus)
    codes = {**previous, **current}; eans = {sku.ean: sku for sku in skus if sku.ean}
    catalog_hash = digest({'sources': catalog_hash, 'aliases': {code: sku.id for code, sku in previous.items()}})
    names = {}
    for sku in skus: names.setdefault(normalized_name(sku.name), []).append(sku)
    seen_codes = set(); seen_external = set(); records = []
    for number, values, types in parsed['records']:
        facts = {field: values.get(headers[column], '') for field, column in body.mapping.items()}
        defects = []; suggestions = []; candidates = {}
        for field in ('code', 'ean'):
            if facts.get(field) and types.get(headers[body.mapping[field]]) == 'n':
                defects.append({'code': 'numeric_identifier', 'field': field, 'message': 'Идентификатор должен быть текстом: ведущие нули/числовой формат не восстанавливаются'})
        if facts.get('ean'):
            try: ProductInput.validate_ean(facts['ean'])
            except ValueError as error: defects.append({'code': 'invalid_ean', 'field': 'ean', 'message': str(error)})
        code = facts.get('code', '').strip().upper()
        if code:
            if code in seen_codes: defects.append({'code': 'duplicate_code', 'field': 'code', 'message': 'Повтор артикула внутри матрицы'})
            seen_codes.add(code)
        for field, lookup, reason in [('ean', eans, 'exact_ean'), ('code', codes, 'exact_internal_code')]:
            candidate = lookup.get(facts.get(field, '').upper() if field == 'code' else facts.get(field))
            if candidate: candidates.setdefault(candidate.id, {'sku_id': candidate.id, 'sku_version': candidate.version, 'code': candidate.code, 'name': candidate.name, 'ean': candidate.ean, 'reasons': []})['reasons'].append(reason)
        for candidate in names.get(normalized_name(facts.get('name', '')), [])[:8]:
            candidates.setdefault(candidate.id, {'sku_id': candidate.id, 'sku_version': candidate.version, 'code': candidate.code, 'name': candidate.name, 'ean': candidate.ean, 'reasons': []})['reasons'].append('normalized_name_hint_manual_only')
        for column in body.links:
            external = values.get(headers[column.column], '')
            if not external: continue
            if types.get(headers[column.column]) == 'n' or re.fullmatch(r'[+-]?\d+(?:\.\d+)?[Ee][+-]?\d+', external): defects.append({'code': 'numeric_identifier', 'field': column.column, 'message': 'Внешний идентификатор должен быть текстом, без научной записи/восстановления нулей'})
            key = (column.system, column.account_id, external)
            if key in seen_external: defects.append({'code': 'duplicate_external', 'field': column.column, 'message': 'Внешний ID повторяется внутри матрицы'})
            seen_external.add(key)
            conflict = next((link for link in existing_links if (link.system, link.account, link.external_id) == key), None)
            suggestions.append({'system': column.system, 'account_id': column.account_id, 'account_name': accounts[column.account_id].name, 'external_id': external,
                                'existing_sku_id': conflict.sku_id if conflict else None, 'status_on_create': 'suggested'})
        product = None; creation_errors = []
        try:
            fields = {**{k:v for k,v in facts.items() if k not in EXTRA_FIELDS}, 'ean': facts.get('ean') or None, 'stock': facts.get('stock') or '0'}
            for field in ('price', 'cost'):
                if field in fields: fields[field] = fields[field].replace(',', '.')
            product = ProductInput.model_validate(fields)
        except ValidationError as error:
            creation_errors = [{'field': '.'.join(map(str, item['loc'])), 'message': item['msg']} for item in error.errors()]
        from ..services.matrix_extended import validate_extras, changes
        defects.extend(validate_extras(facts, user))
        for candidate in candidates.values():
            candidate['changes'] = changes(db, user, next(s for s in skus if s.id == candidate['sku_id']), facts)
        records.append({'row': number, 'facts': facts, 'candidates': list(candidates.values()), 'links': suggestions, 'defects': defects,
                        'new_product_errors': creation_errors, 'requires_manual_selection': True, 'product': product})
    return parsed, records, skus, existing_links, catalog_hash


def public_rows(records):
    return [{key: value for key, value in row.items() if key != 'product'} for row in records]


@router.get('/accounts')
def available_accounts(response: Response, user=Depends(require('catalog.write')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    rows = db.scalars(select(IntegrationAccount).where(IntegrationAccount.tenant_id == user['tenant_id'], IntegrationAccount.system.in_(['onec', 'wb', 'ozon'])).order_by(IntegrationAccount.id).limit(100)).all()
    return [{'id': row.id, 'system': row.system, 'name': row.name} for row in rows]


@router.post('/inspect')
def inspect_file(body: Inspect, response: Response, user=Depends(require('catalog.write'))):
    response.headers['Cache-Control'] = 'no-store'
    try: parsed = workbook(body.xlsx_base64, body.sheet_name, body.header_row)
    except ValueError as error: raise HTTPException(422, str(error)) from None
    headers = parsed.get('headers', {})
    return {'source_sha256': parsed['source_sha256'], 'sheets': parsed['sheets'], 'headers': list(headers.values()),
        'sample_rows': [{'row': number, 'cells': {header: values.get(col, '') for col, header in headers.items()}} for number, values, _ in parsed.get('records', [])[:5]],
        'parser': parsed['parser'], 'maximum_rows': 500, 'external_connections': False}


@router.post('/preview')
def preview(body: Preview, response: Response, user=Depends(require('catalog.write')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    parsed, records, _, _, catalog_hash = preview_data(db, user, body)
    return {'source_sha256': parsed['source_sha256'], 'catalog_hash': catalog_hash, 'sheet_name': body.sheet_name,
            'headers': list(parsed['headers'].values()), 'rows': public_rows(records), 'dry_run': True,
            'confidence': 'deterministic_evidence_only_not_probability', 'automatic_confirmation': False}


@router.post('/apply')
def apply(body: Apply, user=Depends(require('catalog.write')), db=Depends(db_session)):
    from ..services.matrix_extended import EXTRA_FIELDS, apply_rows
    if set(body.mapping) & EXTRA_FIELDS or any(s.mode == 'update' for s in body.selections):
        return apply_rows(body, user, db)
    from ..services.catalog_code_reservation import guard_codes,writer_lease
    writer_lease(db)
    request_hash = digest(body.model_dump())
    batch = db.scalar(select(ImportBatch).where(ImportBatch.tenant_id == user['tenant_id'], ImportBatch.stream == STREAM, ImportBatch.source_key == body.idempotency_key))
    if batch:
        if batch.payload_hash != request_hash: raise HTTPException(409, 'Ключ импорта использован для других данных')
        return {**batch.payload['result'], 'unchanged': True}
    # Read structural candidates without row locks, acquire all creation code
    # locks first, then recapture and validate every source under old row locks.
    _, preliminary, _, _, _=preview_data(db,user,body,lock=False)
    candidates={row['row']:row for row in preliminary}
    codes=[candidates[item.row]['product'].code for item in body.selections
        if item.mode=='create' and item.row in candidates and candidates[item.row]['product'] is not None]
    if codes:guard_codes(db,user['tenant_id'],codes)
    parsed, records, skus, links, catalog_hash = preview_data(db, user, body, lock=True)
    if parsed['source_sha256'] != body.source_sha256 or catalog_hash != body.catalog_hash:
        raise HTTPException(409, 'Источник/справочник изменился; повторите предпросмотр')
    rows = {row['row']: row for row in records}; selected = set(); by_id = {sku.id: sku for sku in skus}; by_code = {sku.code: sku for sku in skus}
    plans = []; targets = set()
    for selection in body.selections:
        if selection.row not in rows or selection.row in selected or len(selection.reason.strip()) < 3: raise HTTPException(422, 'Выберите отдельные строки с содержательным основанием')
        selected.add(selection.row); row = rows[selection.row]
        if selection.mode == 'skip': continue
        if row['defects']: raise HTTPException(422, 'Выбранная строка содержит дефекты')
        if selection.mode == 'existing':
            sku = by_id.get(selection.sku_id)
            if not sku: raise HTTPException(404, 'SKU не найден в вашей организации')
            if selection.sku_version != sku.version: raise HTTPException(409, 'Выбранный SKU изменился; повторите предпросмотр')
        else:
            if selection.sku_id is not None or selection.sku_version is not None or row['product'] is None: raise HTTPException(422, 'Для нового SKU нужны валидные факты и отсутствие ссылки на существующий SKU')
            if row['product'].code in by_code: raise HTTPException(409, 'Артикул уже существует; выберите существующий SKU')
            sku = product_policy_defaults.initialize(db, SKU(tenant_id=user['tenant_id'], **row['product'].model_dump()))
        for link in row['links']:
            identity = (selection.sku_id or row['product'].code, link['system'], link['account_id'])
            if identity in targets: raise HTTPException(422, 'Несколько строк предлагают связь одного SKU с кабинетом')
            targets.add(identity)
            for existing in links:
                same_external = (existing.system, existing.account, existing.external_id) == (link['system'], link['account_id'], link['external_id'])
                same_slot = (existing.sku_id, existing.system, existing.account) == (selection.sku_id, link['system'], link['account_id'])
                if (same_external or same_slot) and not (same_external and same_slot): raise HTTPException(409, 'Внешний ID или кабинет уже связан с другим товаром')
        plans.append((selection, row, sku))
    result = {'created': 0, 'existing': 0, 'suggested': 0, 'skipped': sum(item.mode == 'skip' for item in body.selections), 'rows': []}
    try:
        for selection, row, sku in plans:
            if selection.mode == 'create':
                db.add(sku); db.flush(); result['created'] += 1
                emit(db, user['tenant_id'], 'sku.created', {'sku_id': sku.id, 'code': sku.code})
            else: result['existing'] += 1
            for proposal in row['links']:
                if any((link.sku_id, link.system, link.account, link.external_id) == (sku.id, proposal['system'], proposal['account_id'], proposal['external_id']) for link in links): continue
                value = LinkInput(sku_id=sku.id, system=proposal['system'], account=proposal['account_id'], external_id=proposal['external_id'])
                link = ProductLink(tenant_id=user['tenant_id'], **value.model_dump()); db.add(link); links.append(link)
                log(db, user, 'sku.link_suggested', {'sku_id': sku.id, 'system': proposal['system'], 'source_sha256': body.source_sha256, 'row': selection.row})
                result['suggested'] += 1
            result['rows'].append({'row': selection.row, 'sku_id': sku.id, 'mode': selection.mode})
        payload = {'source_sha256': body.source_sha256, 'sheet_name': body.sheet_name, 'header_row': body.header_row,
            'mapping': body.mapping, 'links': [column.model_dump() for column in body.links], 'selections': [selection.model_dump() for selection in body.selections], 'result': result}
        db.add(ImportBatch(tenant_id=user['tenant_id'], stream=STREAM, source_key=body.idempotency_key, payload_hash=request_hash, payload=payload, row_count=len(body.selections)))
        log(db, user, 'catalog.xlsx_staged', {'source_sha256': body.source_sha256, 'created': result['created'], 'suggested': result['suggested'], 'automatic_confirmation': False})
        db.commit()
    except (IntegrityError, ValidationError):
        db.rollback(); raise HTTPException(409, 'Связи/артикул/EAN изменились или невалидны; повторите предпросмотр') from None
    return {**result, 'unchanged': False}


@router.get('/template')
def template(user=Depends(require('catalog.write'))):
    from ..services.product_template import workbook_bytes
    return Response(workbook_bytes(), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition':'attachment; filename="products-template.xlsx"', 'Cache-Control':'no-store'})
