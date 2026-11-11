"""Versioned production grounds. External documents are human attestations, not integrations."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from ..contract_models import SupplierContract
from ..packaging_models import PackagingLabel
from ..security import permissions
from .discovery import digest
from . import approval_objects, packaging
from .recurring_v2 import today

KINDS = {'contract': 'Подписанный договор', 'packaging': 'Утверждённая упаковка'}


def registered(db, row, kind, identity, lock=False):
    model = SupplierContract if kind == 'contract' else PackagingLabel
    query = select(model).where(model.tenant_id == row.tenant_id, model.id == identity)
    try:
        source = db.scalar(query.with_for_update(nowait=True).execution_options(populate_existing=True) if lock else query)
    except DBAPIError as error:
        if getattr(error.orig, 'sqlstate', None) == '55P03':
            raise HTTPException(409, 'Основание занято другим действием; перечитайте досье') from None
        raise
    if source is None:
        raise HTTPException(404, 'Основание не найдено в вашей организации')
    if kind == 'contract':
        if source.supplier_id != row.supplier_id:
            raise HTTPException(422, 'Договор относится к другому производителю')
        if source.status != 'signed' or not source.signed_reference.strip() or not source.signed_on or source.signed_on > today():
            raise HTTPException(422, 'Нужен подписанный договор с датой и ссылкой на подписанный документ')
        label = source.reference
        approved_by = source.approved_by
    else:
        if source.sku_id != row.sku_id:
            raise HTTPException(422, 'Макет относится к другому товару')
        if source.status != 'approved' or not source.approved_by:
            raise HTTPException(422, 'Нужен утверждённый макет упаковки')
        current = packaging.source(db, row.tenant_id, source.sku_id, lock=lock)
        if source.source_snapshot != current or not current['food']['technical_complete']:
            raise HTTPException(409, 'Данные макета изменились; пересоберите и согласуйте актуальную упаковку')
        label = source.title
        approved_by = source.approved_by
    object_type = 'contract' if kind == 'contract' else 'packaging_label'
    fingerprint = digest({'id': source.id, 'version': source.version,
        'data': approval_objects.snapshot(object_type, source), 'approved_by': approved_by})
    return {'reference_id': source.id, 'reference_version': source.version, 'fingerprint': fingerprint, 'label': label}


def status(db, row, context_hash, lock=False):
    records = row.decisions.get('production_basis', {})
    result = {}
    for kind, label in KINDS.items():
        record = records.get(kind)
        state, reason = 'missing', 'Добавьте основание'
        intact = isinstance(record, dict) and record.get('record_hash') == digest({key: value for key, value in record.items() if key != 'record_hash'})
        if intact and record.get('context_hash') == context_hash:
            if record.get('mode') == 'manual' and all(record.get(k) for k in ('document_ref', 'document_version', 'decided_by', 'observed_on', 'actor')):
                state, reason = 'current', 'Подтверждено человеком; внешняя актуальность автоматически не проверяется'
            elif record.get('mode') == 'registered':
                try:
                    current = registered(db, row, kind, record.get('reference_id'), lock=lock)
                    if current['fingerprint'] == record.get('fingerprint'):
                        state, reason = 'current', 'Текущая версия документа в приложении'
                    else:
                        state, reason = 'stale', 'Версия основания изменилась; требуется повторная сверка'
                except HTTPException as error:
                    if lock and error.status_code == 409 and 'занято' in str(error.detail): raise
                    state, reason = 'stale', str(error.detail)
        elif record:
            state, reason = 'stale', 'Основания разработки изменились; подтвердите актуальный документ'
        result[kind] = {'state': state, 'label': label, 'reason': reason,
            'mode': record.get('mode') if isinstance(record, dict) else None,
            'external_verified': False}
    return result


def options(db, user, row):
    result = {'contract': [], 'packaging': []}
    perms = permissions(user)
    choices = [('contract', SupplierContract, SupplierContract.supplier_id == row.supplier_id, 'suppliers.read'),
               ('packaging', PackagingLabel, PackagingLabel.sku_id == row.sku_id, 'design.read')]
    for kind, model, scope, permission in choices:
        if permission not in perms: continue
        for source in db.scalars(select(model).where(model.tenant_id == row.tenant_id, scope)
                .order_by(model.updated_at.desc(), model.id).limit(100)):
            try: result[kind].append(registered(db, row, kind, source.id))
            except HTTPException: continue
    return result


def make_record(db, user, row, body, context_hash):
    if not permissions(user) & {'ideas.write', 'procurement.write'}:
        raise HTTPException(403, 'Нет права регистрировать основание производства')
    if not row.sku_id or not row.supplier_id:
        raise HTTPException(422, 'Сначала свяжите товар и производителя')
    if body.context_hash != context_hash:
        raise HTTPException(409, 'Основания разработки изменились; обновите досье, сохранив введённые данные')
    record = {'kind': body.kind, 'mode': body.mode, 'source_note': body.source_note.strip(),
        'context_hash': context_hash, 'revision': row.revision, 'actor': user['id'], 'external_verified': False}
    if body.mode == 'registered':
        permission = 'suppliers.read' if body.kind == 'contract' else 'design.read'
        if permission not in permissions(user): raise HTTPException(403, 'Нет права читать выбранный документ')
        if not body.reference_id or body.reference_version is None:
            raise HTTPException(422, 'Выберите текущий документ и его версию')
        current = registered(db, row, body.kind, body.reference_id, lock=True)
        if current['reference_version'] != body.reference_version:
            raise HTTPException(409, 'Документ изменился; выберите его текущую версию')
        record.update(current)
    else:
        if not body.confirmed or any(not (getattr(body, key) or '').strip() for key in ('document_ref', 'document_version', 'decided_by')) or not body.observed_on:
            raise HTTPException(422, 'Укажите документ, его версию, согласующего, дату и подтвердите результат сверки')
        if body.observed_on > today(): raise HTTPException(422, 'Подтверждение документа не может быть из будущего')
        record.update(document_ref=body.document_ref.strip(), document_version=body.document_version.strip(),
            decided_by=body.decided_by.strip(), observed_on=body.observed_on.isoformat())
    return record
