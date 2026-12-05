"""Supplier profiles and presentation only; legacy purchasing remains authoritative."""
import base64
from datetime import datetime, timezone, date
from decimal import Decimal
from html import escape
from io import BytesIO

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer

from ..contract_models import SupplierContract
from ..attachment_models import Attachment
from ..models import SKU
from ..security import permissions
from ..workspace_models import PurchaseOrder, Receipt, Supplier, Quote
from . import procurement_reads, purchase_orders_v2, supplier_directory
from .audit import log
from . import xlsx_export as xl
from .operations import claim, owned

def profile(db, user, identity):
    from ..domains.discovery import profile as manufacturer_profile
    return {'profile': manufacturer_profile(identity, user, db), 'profile_available': True, 'profile_reason': None}


def supplier_detail(db, user, identity):
    from ..domains.contracts import serialize
    from .supplier_quote_page import present as present_quotes
    from .access_scope_guard import context_for_actor, sku_predicates
    row = owned(db, Supplier, identity, user['tenant_id'])
    order_access = 'procurement.read' in permissions(user)
    orders = list(db.scalars(procurement_reads.order_query(user, True)
        .where(PurchaseOrder.supplier_id == identity).order_by(PurchaseOrder.created_at.desc()).limit(100))) if order_access else []
    contracts = list(db.scalars(select(SupplierContract).where(SupplierContract.tenant_id == user['tenant_id'],
        SupplierContract.supplier_id == identity).order_by(SupplierContract.created_at.desc()).limit(100)))
    # Legacy supplier-quote ACL is suppliers.read, including its exact money fields.
    quotes = list(db.scalars(select(Quote).where(Quote.tenant_id == user['tenant_id'],
        Quote.supplier_id == identity).order_by(Quote.created_at.desc(), Quote.id.desc()).limit(100)))
    products = db.execute(select(SKU.id, SKU.name, SKU.code, SKU.version).where(
        *sku_predicates(db, context_for_actor(user)), SKU.status.not_in(('paused', 'archived')))
        .order_by(SKU.name, SKU.id).limit(1001)).mappings().all() if 'suppliers.write' in permissions(user) else []
    return {**supplier_directory.present(db, user, [row])[0], **profile(db, user, identity),
            'orders': procurement_reads.orders(db, user, orders, True),
            'orders_available': order_access,
            'orders_reason': None if order_access else 'Для истории заказов нужно право просмотра закупок',
            'contracts': [serialize(db, contract, user) for contract in contracts],
            'quotes': present_quotes(db, user, quotes), 'products': [dict(product) for product in products[:1000]],
            'products_truncated': len(products) > 1000,
            'history_limit': 100, 'can_write': 'suppliers.write' in permissions(user)}


def save_supplier(db, user, body, identity=None):
    fields = body.model_dump(exclude={'version'})
    row = owned(db, Supplier, identity, user['tenant_id']) if identity else Supplier(tenant_id=user['tenant_id'], **fields)
    if identity:
        before = {key: getattr(row, key) for key in fields}
        claim(db, row, body.version)
        for key, value in fields.items(): setattr(row, key, value)
    else:
        before = {}
        db.add(row)
    try:
        db.flush()
        log(db, user, 'supplier.updated' if identity else 'supplier.created',
            {'id': row.id, 'version': row.version, 'before': before, 'after': fields})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Поставщик с таким названием уже есть; обновите карточку') from None
    return supplier_detail(db, user, row.id)


def order_detail(db, user, identity):
    rows = purchase_orders_v2.listing(db, user, order_id=identity)['items']
    if not rows: raise HTTPException(404, 'Заказ не найден')
    item = rows[0]
    sku = owned(db, SKU, item['sku_id'], user['tenant_id'])
    item['registered_stock'] = sku.stock
    item['stock_basis'] = 'Внутренний учёт; остатки фулфилмента и площадок сверяются отдельно'
    from . import order_payments
    if order_payments.read_right(user):
        from ..domains.order_payments import context
        from fastapi import Response
        item['payment'] = context(identity, Response(), user, db)
    else:
        item['payment'] = None
    return item


def receipt_listing(db, user):
    rows = list(db.scalars(procurement_reads.lot_query(user, True).order_by(Receipt.created_at.desc()).limit(500)))
    return {'items': procurement_reads.lots(db, user, rows, True), 'limit': 500,
            'can_write': 'procurement.write' in permissions(user)}


def receipt_documents(db, user, identity):
    from .receipt_evidence import context
    from ..domains.attachments import presentation
    row, _ = context(db, user['tenant_id'], identity)
    files = db.scalars(select(Attachment).options(defer(Attachment.data)).where(
        Attachment.tenant_id == user['tenant_id'], Attachment.object_type == 'receipt',
        Attachment.object_id == identity).order_by(Attachment.created_at.desc()).limit(100)).all()
    return {'object_version': row.version, 'can_upload': 'procurement.write' in permissions(user),
            'attachments': [presentation(item) for item in files], 'limit': 100}


def upload_receipt_document(db, user, identity, body, response):
    from .attachments import decode_file
    from .receipt_evidence import context
    from ..domains.attachments import presentation
    if body.mime_type not in {'application/pdf', 'text/plain'}:
        raise HTTPException(422, 'Для фото используйте фиксацию доказательства приёмки; документы — PDF или TXT')
    row, _ = context(db, user['tenant_id'], identity, lock=True)
    if row.version != body.object_version: raise HTTPException(409, 'Акт изменился; обновите карточку')
    data, digest = decode_file(body.file_name, body.mime_type, body.content_base64)
    duplicate = db.scalar(select(Attachment).options(defer(Attachment.data)).where(
        Attachment.tenant_id == user['tenant_id'], Attachment.object_type == 'receipt',
        Attachment.object_id == identity, Attachment.sha256 == digest))
    if duplicate:
        response.status_code = 200
        return {'attachment': presentation(duplicate), 'parent_version': row.version, 'duplicate': True}
    if db.scalar(select(Attachment.id).where(Attachment.tenant_id == user['tenant_id'],
        Attachment.object_type == 'receipt', Attachment.object_id == identity).offset(99).limit(1)):
        raise HTTPException(422, 'Достигнут предел документов акта')
    claim(db, row, body.object_version)
    item = Attachment(tenant_id=user['tenant_id'], object_type='receipt', object_id=identity,
        object_version=row.version, file_name=body.file_name, mime_type=body.mime_type,
        note=body.note.strip(), data=data, size=len(data), sha256=digest, creator=user['id'])
    db.add(item)
    try:
        db.flush()
        log(db, user, 'attachment.created', {'id': item.id, 'object_type': 'receipt', 'object_id': identity,
            'object_version': row.version, 'size': len(data), 'sha256': digest})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Документ уже загружен; обновите карточку') from None
    return {'attachment': presentation(item), 'parent_version': row.version, 'duplicate': False}


def order_export(db, user, identity):
    item = order_detail(db, user, identity)
    wb = xl.workbook()
    monetary = 'unit_cost' in item
    headers = ['Заказ', 'Поставщик', 'Артикул', 'Товар', 'Количество, шт.', 'Ожидаем', 'Статус', 'Принято, шт.', 'Брак, шт.']
    values = [item['id'], item['supplier_name'], item['sku_code'], item['sku_name'], item['quantity'],
              date.fromisoformat(item['expected_on']), item['stage'], item['accepted'], item['defective']]
    if monetary:
        headers += ['Цена за шт., ₽', 'Сумма, ₽']
        values += [Decimal(item['unit_cost']), Decimal(item['total'])]
    columns = list(range(len(headers)))
    xl.sheet(wb, 'Заказ поставщику', [values], columns, dict(zip(columns, headers)),
             kinds={9: 'money', 10: 'money'} if monetary else {})
    conditions = [('Период', 'Один заказ'), ('Фильтр: заказ', identity), ('Версия заказа', item['version']),
                  ('Комментарий', item['note']), ('Основания', 'Зафиксированы при создании заказа')]
    basis = item['conditions_basis']
    for key, label in [('lead_days', 'Срок, дней'), ('moq', 'Минимальная партия'), ('pack_size', 'Кратность'), ('fingerprint', 'Отпечаток условий')]:
        conditions.append((label, basis.get(key) if basis.get(key) is not None else 'Нет данных: условие не зафиксировано'))
    return xl.finish(db, user, wb, xl.filename('закупки', 'заказ-' + identity, item['expected_on']), conditions,
                     action='purchase.exported', filters={'id': identity},
                     detail={'id': identity, 'version': item['version'], 'cost_visible': monetary})


def order_print(db, user, identity):
    item = order_detail(db, user, identity)
    e = lambda value: escape(str(value))
    rows = [('Поставщик', item['supplier_name']), ('Товар', item['sku_name']), ('Артикул', item['sku_code']),
            ('Количество, шт.', item['quantity']), ('Ожидаем', date.fromisoformat(item['expected_on']).strftime('%d.%m.%Y')),
            ('Статус', item['stage']), ('Комментарий', item['note'])]
    if 'unit_cost' in item:
        rub = lambda value: f'{Decimal(value):,.2f}'.replace(',', ' ').replace('.', ',') + ' ₽'
        rows += [('Цена за шт.', rub(item['unit_cost'])), ('Сумма', rub(item['total']))]
    basis = item['conditions_basis']
    rows += [('Минимальная партия', basis.get('moq') or 'Нет данных'), ('Кратность', basis.get('pack_size') or 'Нет данных'),
             ('Срок, дней', basis.get('lead_days') if basis.get('lead_days') is not None else 'Нет данных')]
    return '<!doctype html><html lang="ru"><meta charset="utf-8"><title>Заказ поставщику</title><body><h1>Заказ '+e(identity)+'</h1><table>'+''.join('<tr><th scope="row">'+e(label)+'</th><td>'+e(value)+'</td></tr>' for label, value in rows)+'</table><p>Внутренний документ. Сформировано '+datetime.now(timezone.utc).strftime('%d.%m.%Y %H:%M UTC')+'</p></body></html>'


def can_approve_orders(user):
    return 'procurement.write' in permissions(user) and purchase_orders_v2.manager(user)


def missing_parameters(db, user, day):
    from . import procurement_conditions
    from .access_scope_guard import context_for_actor, sku_predicates

    products = db.scalars(select(SKU.id).where(
        *sku_predicates(db, context_for_actor(user)),
        SKU.status.not_in(('paused', 'archived')), SKU.is_component.is_(False),
    )).all()
    if not products:
        return 0
    source = procurement_conditions.Context(db, user['tenant_id'], day)
    missing = 0
    for sku in products:
        supplier = source.primary(sku)
        if not supplier or source.resolve(sku, supplier)['missing']:
            missing += 1
    return missing


def pending_article_counts(db, user):
    from ..warehouse_stock_models import FulfillmentDecision
    from . import onec_stock

    tenant = user['tenant_id']
    decisions = set(db.scalars(select(FulfillmentDecision.code).where(
        FulfillmentDecision.tenant_id == tenant, FulfillmentDecision.kind == 'article',
        FulfillmentDecision.status == 'pending')))
    rows = onec_stock.overview(db, tenant)['products']
    unmatched = {item['code'] for item in rows if not item['sku'] and not item['has_decision']}
    return len(unmatched | decisions), bool(unmatched)
