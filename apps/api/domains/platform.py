import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..services import product_policy_defaults
from ..models import SKU, Task, now
from ..workspace_models import IntegrationAccount, ImportBatch, OutboxEvent
from ..security import db_session, permissions, require
from ..services.audit import log
from ..services.operations import emit, exception_task
from .catalog import ProductInput, product_dict

router = APIRouter(tags=['platform'])
SYSTEMS = ('wb', 'ozon', 'ozon_perf', 'onec', 'bitrix24', 'max', 'telegram', 'email', 'chz', 'edo', 'bank', 'market_analytics')


class AccountInput(BaseModel):
    system: Literal['wb', 'ozon', 'ozon_perf', 'onec', 'bitrix24', 'max', 'telegram', 'email', 'chz', 'edo', 'bank', 'market_analytics']
    name: str = Field(min_length=2, max_length=100)
    secret_ref: str = Field(min_length=3, max_length=200, pattern=r'^secret://[a-zA-Z0-9_./-]+$')
    scopes: list[str] = Field(default_factory=list, max_length=30)
    expires_at: datetime | None = None

    @field_validator('expires_at')
    @classmethod
    def timezone_required(cls, value):
        if value and not value.tzinfo: raise ValueError('Укажите часовой пояс даты истечения')
        return value.astimezone(timezone.utc) if value else None


@router.post('/integration-accounts', status_code=201)
def account_create(body: AccountInput, user=Depends(require('integrations.write')), db=Depends(db_session)):
    row = IntegrationAccount(tenant_id=user['tenant_id'], **body.model_dump())
    db.add(row)
    try: db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Такой кабинет уже зарегистрирован')
    log(db, user, 'integration.registered', {'id': row.id, 'system': row.system, 'name': row.name})
    db.commit()
    return {'id': row.id, 'status': 'unverified', 'connected': False}


@router.get('/integration-accounts')
def accounts(user=Depends(require('integrations.read')), db=Depends(db_session)):
    manage = 'integrations.write' in permissions(user)
    result = []
    for row in db.scalars(select(IntegrationAccount).where(IntegrationAccount.tenant_id == user['tenant_id'])):
        item = {k: getattr(row, k) for k in ('id', 'system', 'name', 'status', 'expires_at', 'updated_at')}
        if manage: item.update(secret_ref=row.secret_ref, scopes=row.scopes)
        result.append(item)
    return result


@router.get('/data/imports')
def imports(user=Depends(require('integrations.read')), db=Depends(db_session)):
    financial = 'finance.read' in permissions(user)
    return [{k: getattr(b, k) for k in ('id', 'stream', 'source_key', 'revision', 'row_count', 'updated_at')} for b in db.scalars(select(ImportBatch).where(ImportBatch.tenant_id == user['tenant_id']).order_by(ImportBatch.updated_at.desc())) if financial or not b.stream.startswith('finance:')]


class CatalogImport(BaseModel):
    source_key: str = Field(min_length=1, max_length=120)
    csv_text: str = Field(min_length=1, max_length=2000000)
    delimiter: Literal[';', ','] = ';'
    mapping: dict[Literal['code', 'name', 'category', 'price', 'cost', 'stock', 'brand', 'ean'], str]
    dry_run: bool = True


def checked_csv_rows(reader):
    # The stdlib parser can fail while advancing the iterator, before per-row
    # domain validation. Keep parsing bounded by its existing field-size cap.
    try:
        yield from enumerate(reader, 2)
    except csv.Error:
        raise HTTPException(422, 'Некорректный CSV: проверьте кавычки и размер полей') from None


@router.post('/catalog-import')
def catalog_import(body: CatalogImport, user=Depends(require('catalog.write')), db=Depends(db_session)):
    from ..services.catalog_code_reservation import guard_codes,writer_lease
    if not body.dry_run:writer_lease(db)
    required = {'code', 'name', 'category', 'price', 'cost'}
    if not required <= body.mapping.keys(): raise HTTPException(422, 'Укажите колонки: артикул, название, категория, цена и себестоимость')
    reader = csv.DictReader(io.StringIO(body.csv_text.lstrip('\ufeff')), delimiter=body.delimiter, strict=True)
    try:
        fieldnames = reader.fieldnames
    except csv.Error:
        raise HTTPException(422, 'Некорректный CSV: проверьте заголовок и размер полей') from None
    if not fieldnames or not set(body.mapping.values()) <= set(fieldnames): raise HTTPException(422, 'Колонки из настроек не найдены в файле')
    parsed, defects, seen = [], [], set()
    existing = {s.code: s for s in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']))}
    eans = {s.ean for s in existing.values() if s.ean}
    for number, line in checked_csv_rows(reader):
        if number > 10001: raise HTTPException(422, 'Максимум 10 000 строк за импорт')
        try:
            if None in line: raise ValueError('Лишние поля; проверьте разделитель')
            fields = {key: (line[column] or '').strip() for key, column in body.mapping.items()}
            for k in ['price', 'cost']: fields[k] = fields[k].replace(',', '.')
            fields['stock'] = fields.get('stock') or '0'
            fields['ean'] = fields.get('ean') or None
            sku = ProductInput.model_validate(fields)
            if sku.code in seen: raise ValueError('Повтор артикула внутри файла')
            seen.add(sku.code)
            if sku.code not in existing and sku.ean:
                if sku.ean in eans: raise ValueError('EAN уже принадлежит другому SKU')
                eans.add(sku.ean)
            parsed.append((number, sku))
        except (ValidationError, ValueError) as error:
            defects.append({'row': number, 'reason': str(error)[:500]})
    if not parsed and not defects: raise HTTPException(422, 'Нет строк данных')
    report = {'rows': len(parsed) + len(defects), 'new': sum(s.code not in existing for _, s in parsed), 'existing': sum(s.code in existing for _, s in parsed), 'defects': defects, 'dry_run': body.dry_run, 'existing_policy': 'Существующие SKU сохраняются; массовое изменение запрещено этим импортом'}
    if body.dry_run or defects:
        return report
    payload = {'source_key': body.source_key, 'csv_text': body.csv_text, 'mapping': body.mapping, 'delimiter': body.delimiter}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    batch = db.scalar(select(ImportBatch).where(ImportBatch.tenant_id == user['tenant_id'], ImportBatch.stream == 'catalog:csv', ImportBatch.source_key == digest))
    if batch: return {**report, 'unchanged': True, 'created': 0}
    # CSV retains its existing 10,000-row limit. All candidate creation codes
    # are sorted globally before bounded 500-code batches take shared locks.
    new_codes=sorted({item.code for _,item in parsed if item.code not in existing})
    for offset in range(0,len(new_codes),500):guard_codes(db,user['tenant_id'],new_codes[offset:offset+500])
    existing={sku.code:sku for sku in db.scalars(select(SKU).where(SKU.tenant_id==user['tenant_id']).execution_options(populate_existing=True))}
    report.update(new=sum(item.code not in existing for _,item in parsed),existing=sum(item.code in existing for _,item in parsed))
    for _, item in parsed:
        if item.code not in existing:
            sku = product_policy_defaults.initialize(db, SKU(tenant_id=user['tenant_id'], **item.model_dump()))
            db.add(sku)
            db.flush()
            emit(db, user['tenant_id'], 'sku.created', {'sku_id': sku.id, 'code': sku.code})
    db.add(ImportBatch(tenant_id=user['tenant_id'], stream='catalog:csv', source_key=digest, payload_hash=digest, payload=payload, row_count=len(parsed)))
    log(db, user, 'catalog.imported', {'source': body.source_key, 'created': report['new'], 'existing': report['existing']})
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Справочник изменился во время импорта; повторите предпросмотр')
    return {**report, 'created': report['new'], 'unchanged': False}


@router.get('/assistant/tasks')
def assistant_tasks(user=Depends(require('tasks.read')), db=Depends(db_session)):
    from ..main import visible_tasks
    records = visible_tasks(db, user)
    return {'source': '/tasks', 'generated_by': 'deterministic_tool', 'open': sum(t.status not in ('done', 'cancelled') for t in records), 'overdue': sum(t.status not in ('done', 'cancelled') and t.due_at is not None and t.due_at.replace(tzinfo=now().tzinfo) < now() for t in records), 'message': 'Сводка по задачам, доступным вашей роли. Финансовые данные в этот инструмент не входят.'}


@router.get('/platform/status')
def status(user=Depends(require('integrations.read')), db=Depends(db_session)):
    tenant = user['tenant_id']
    pending = len(db.scalars(select(OutboxEvent).where(OutboxEvent.tenant_id == tenant, OutboxEvent.processed_at.is_(None))).all())
    return {'pending_events': pending, 'external_writes_enabled': False, 'ai_provider_configured': False, 'storage': 'database', 'as_of': now()}
