"""Procurement operations reuse the core's access checks, CAS and evidence.

Read facades keep the existing, bounded contracts. Mutations whose core
service does not audit are committed here with their audit event.
"""
from ...security import effective_roles
from datetime import date, datetime, timezone
from functools import wraps
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...domains import (
    disposal, lot_allocations, quarantine, shipment_plans, supplier_sku_conditions,
    suppliers_parameters, supply, supply_risk,
)
from ...models import SKU
from ...security import actor, db_session, permissions, require
from ...services import shipment_plans as shipments, supplier_sku_conditions as conditions
from ...services.access_scope_guard import context_for_actor, sku_predicates
from ...services.audit import log
from ...workspace_models import Supplier
from . import parameter_schemas as parameters
from ...services import batch_procurement_parameters as parameter_batch
from .ops_common import private_response, whole_assortment

Data = dict[str, JsonValue]
router = APIRouter(
    prefix='/supply/procurement', tags=['platform-procurement-operations'],
    dependencies=[Depends(private_response), Depends(whole_assortment)],
)


def _facade(source, old_prefix, new_prefix, *, omit=(), list_paths=()):
    """Expose core handlers under v3 without weakening their dependencies."""
    for route in source.routes:
        if not isinstance(route, APIRoute) or route.endpoint.__name__ in omit:
            continue
        endpoint = route.endpoint

        def encoded(handler):
            @wraps(handler)
            def call(*args, **kwargs):
                return jsonable_encoder(handler(*args, **kwargs))
            return call

        path = new_prefix + route.path.removeprefix(old_prefix)
        router.add_api_route(
            path, encoded(endpoint), methods=sorted(route.methods),
            status_code=route.status_code,
            response_model=list[Data] if route.path in list_paths and 'GET' in route.methods else Data,
            name='procurement_ops_' + endpoint.__module__.split('.')[-1] + '_' + endpoint.__name__,
            summary=route.summary, dependencies=route.dependencies,
        )


@router.get('/capabilities', response_model=Data)
def capabilities(user=Depends(actor), db=Depends(db_session)):
    rights = permissions(user)
    if 'catalog.read' not in rights or not rights & {'suppliers.read', 'procurement.read'}:
        raise HTTPException(403, 'Нет доступа к закупкам и условиям поставщиков')
    roles = effective_roles(user)
    sku_rows = db.execute(select(SKU.id, SKU.code, SKU.name, SKU.version, SKU.stock)
        .where(*sku_predicates(db, context_for_actor(user)), SKU.status.not_in(('paused', 'archived')))
        .order_by(SKU.name, SKU.id).limit(1001)).mappings().all()
    supplier_rows = db.execute(select(Supplier.id, Supplier.name, Supplier.version)
        .where(Supplier.tenant_id == user['tenant_id'], Supplier.status != 'blocked')
        .order_by(Supplier.name, Supplier.id).limit(1001)).mappings().all()
    return {
        'shipment_write': 'procurement.write' in rights and bool(roles & {'logistician', 'head', 'admin'}),
        'conditions_write': 'suppliers.write' in rights and bool(roles & {'buyer', 'head', 'admin'}),
        'parameters_write': 'suppliers.write' in rights,
        'inventory_write': 'procurement.write' in rights,
        'disposal_approve': 'procurement.write' in rights and bool(roles & {'head', 'admin'}),
        'risk_write': 'procurement.write' in rights,
        'cost_read': 'finance.read' in rights,
        'cost_write': 'finance.write' in rights,
        'skus': [dict(row) for row in sku_rows[:1000]],
        'suppliers': [dict(row) for row in supplier_rows[:1000]],
        'options_truncated': len(sku_rows) > 1000 or len(supplier_rows) > 1000,
        'today': str(date.today()),
    }


def _shipment_write(db, user, action, body, identity=None):
    try:
        row, unchanged = shipments.save(db, user, action, body.model_dump(mode='json'), identity)
        if not unchanged:
            log(db, user, 'procurement.shipment_' + action, {
                'plan_id': row.plan_id, 'evidence_id': row.id, 'version': row.version,
            })
        result = {**shipments.present(db, user, row), 'unchanged': unchanged}
        db.commit()
        return jsonable_encoder(result)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'План или ключ запроса уже изменён; обновите страницу') from None
    except Exception:
        db.rollback()
        raise


@router.post('/shipment-plans', response_model=Data, status_code=201)
def create_shipment(body: shipments.PlanInput, user=Depends(shipment_plans.reader), db=Depends(db_session)):
    return _shipment_write(db, user, 'create', body)


@router.put('/shipment-plans/{identity}', response_model=Data)
def revise_shipment(identity: str, body: shipments.ReviseInput,
                    user=Depends(shipment_plans.reader), db=Depends(db_session)):
    return _shipment_write(db, user, 'revise', body, identity)


@router.post('/shipment-plans/{identity}/sent', response_model=Data)
def send_shipment(identity: str, body: shipments.FactInput,
                  user=Depends(shipment_plans.reader), db=Depends(db_session)):
    return _shipment_write(db, user, 'sent', body, identity)


@router.post('/shipment-plans/{identity}/accepted', response_model=Data)
def accept_shipment(identity: str, body: shipments.FactInput,
                    user=Depends(shipment_plans.reader), db=Depends(db_session)):
    return _shipment_write(db, user, 'accepted', body, identity)


@router.post('/shipment-plans/{identity}/cancel', response_model=Data)
def cancel_shipment(identity: str, body: shipments.CancelInput,
                    user=Depends(shipment_plans.reader), db=Depends(db_session)):
    return _shipment_write(db, user, 'cancel', body, identity)


@router.put('/conditions/pair/{sku_id}/{supplier_id}', response_model=Data)
def save_conditions(sku_id: str, supplier_id: str, body: conditions.Input,
                    user=Depends(actor), db=Depends(db_session)):
    try:
        result = conditions.save(db, user, sku_id, supplier_id, body)
        if not result['unchanged']:
            log(db, user, 'procurement.sku_conditions_changed', {
                'sku_id': sku_id, 'supplier_id': supplier_id,
                'evidence_id': result['id'], 'version': result['version'],
            })
        db.commit()
        return jsonable_encoder(result)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Связь, основной поставщик или ключ запроса уже заняты') from None
    except Exception:
        db.rollback()
        raise


class ShipmentExport(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ids: list[str] = Field(min_length=1, max_length=1000)


class ShipmentWorkbook(BaseModel):
    filename: str
    content_base64: str
    mime_type: str = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


@router.post('/shipment-plans/export', response_model=ShipmentWorkbook)
def export_shipments(body: ShipmentExport, view: Literal['table'] | None = None, user=Depends(shipment_plans.reader), db=Depends(db_session)):
    from ...services import xlsx_export as xl
    if len(body.ids) != len(set(body.ids)):
        raise HTTPException(422, 'Поставка выбрана несколько раз')
    book = xl.workbook()
    dates, rows, table_rows = [], [], []
    for identity in body.ids:
        row = shipments.owned(db, user, identity)
        dates.append(row.planned_on)
        sku = shipments.sku(db, user, row.sku_id)
        status = ('Отменён' if row.cancelled else 'Приёмка завершена' if row.accepted_final
                  else 'Отправлен' if row.sent_units else 'Запланирован')
        rows.append([row.id, sku['code'], sku['name'], xl.human(row.channel), row.account_label,
                     row.origin_label, row.destination_label, row.planned_on, row.planned_units,
                     row.sent_units, row.accepted_units, status, row.source_ref])
        table_rows.append({'product': f"{sku['name']}\n{sku['code']}",
                           'info': f"{xl.human(row.channel)} · {'В пути' if row.sent_units and not row.cancelled and not row.accepted_final else status}",
                           'quantity': f'План: {row.planned_units}\nОтправлено: {row.sent_units} · Принято: {row.accepted_units}',
                           'date': row.planned_on})
    headings = ['План', 'Код товара', 'Товар', 'Площадка', 'Кабинет', 'Откуда', 'Куда',
                'Дата плана', 'План, шт.', 'Отправлено, шт.', 'Принято, шт.', 'Статус', 'Основание']
    if view == 'table':
        from ...services.platform_table_export import columns as displayed
        labels = {'product': 'Товар / партия', 'info': 'Сведения', 'quantity': 'Количество', 'date': 'Дата'}
        selected = displayed(db, user, 'supply.procurement.shipments', list(labels), labels)
        xl.sheet(book, 'Поставки', table_rows, selected, labels)
    else:
        xl.sheet(book, 'Поставки', rows, list(range(len(headings))), dict(enumerate(headings)))
    period = f'{min(dates)}_{max(dates)}'
    return xl.finish(db, user, book, xl.filename('склад', 'планы-поставок', period),
                     [('Период с', min(dates)), ('Период по', max(dates)), ('Назначение', 'Внутренний план поставок')],
                     action='platform.shipments.exported', filters={'ids': body.ids}).json()


# Reuse exact core dependencies and request models. Wrappers only encode dates
# and decimals into the generated JSON contract; no outbound client is involved.
_facade(shipment_plans.router, '/shipment-plans', '/shipment-plans',
        omit=('create', 'revise', 'sent', 'accepted', 'cancel'))
_facade(supplier_sku_conditions.router, '/supplier-sku-conditions', '/conditions', omit=('save',))
_facade(suppliers_parameters.router, '/v2/supply/parameters', '/parameters')
_facade(supply_risk.router, '/supply-risk', '/risks')
_facade(quarantine.router, '', '', list_paths=('/inventory/quarantine',))
_facade(disposal.router, '', '', list_paths=('/inventory/disposals',))
_facade(lot_allocations.router, '/lot-allocations', '/lot-allocations')
_facade(supply.router, '', '',
        omit=tuple(route.endpoint.__name__ for route in supply.router.routes
                   if isinstance(route, APIRoute) and route.path not in
                   ('/inventory/lots', '/inventory/plan', '/inventory/issues')),
        list_paths=('/inventory/lots', '/inventory/issues'))


@router.get('/parameters/workspace', response_model=parameters.ParameterWorkspace)
def parameter_workspace(user=Depends(require('procurement.read')), db=Depends(db_session)):
    return parameter_batch.Workspace(db, user).listing()


@router.post('/parameters/bulk/preview', response_model=parameters.ParameterPreview)
def preview_parameters(body: parameters.ParameterIntent, user=Depends(require('procurement.write')), db=Depends(db_session)):
    return parameter_batch.preview(parameter_batch.Workspace(db, user).edits(body))


@router.post('/parameters/bulk/apply', response_model=parameters.ParameterApplied)
def apply_parameters(body: parameters.ApplyParameters, user=Depends(require('procurement.write')), db=Depends(db_session)):
    intent = body.intent
    identities = [item.sku_id for item in intent.items] if intent.mode == 'selected' else None
    workspace = parameter_batch.Workspace(db, user, lock=True, identities=identities)
    try:
        plans = workspace.edits(intent)
    except HTTPException as error:
        if error.status_code == 422:
            parameter_batch.conflict([row.code for row in body.expected])
        raise
    parameter_batch.check_preview(plans, body.expected)
    return parameter_batch.persist(db, user, plans, origin=intent.mode)
