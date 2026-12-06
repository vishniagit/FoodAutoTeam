"""Storage shared by individual and bulk edits of SKU purchasing parameters."""
from fastapi import HTTPException
from sqlalchemy import select, update

from ..models import SKU
from ..supplier_sku_models import SKUProcurementParameter as Parameter, SKUProcurementParameterHistory as History
from .access_scope_guard import context_for_actor, sku_predicates

FIELDS = ('supplier_id', 'unit_price', 'production_days', 'delivery_days', 'moq', 'pack_units',
          'shelf_life_days', 'safety_days', 'source_ref', 'effective_on')


def products(db, user):
    return select(SKU).where(*sku_predicates(db, context_for_actor(user)), SKU.status.not_in(('paused', 'archived')))


def present(row):
    return {key: str(value) if key in ('unit_price', 'effective_on') and value is not None else value
            for key in FIELDS for value in (getattr(row, key),)}


def store(db, user, sku_id, row, version, values):
    """The caller locks SKU rows first and owns the transaction and audit event."""
    tenant = user['tenant_id']
    if row is None:
        if version != 0:
            raise HTTPException(409, 'Параметры изменились; обновите таблицу')
        row = Parameter(tenant_id=tenant, sku_id=sku_id, version=1, **values)
        db.add(row)
        db.flush()
    else:
        changed = db.execute(update(Parameter).where(Parameter.id == row.id, Parameter.tenant_id == tenant,
            Parameter.version == version).values(**values, version=version + 1))
        if changed.rowcount != 1:
            raise HTTPException(409, 'Параметры изменились; обновите таблицу')
        db.refresh(row)
    db.add(History(tenant_id=tenant, sku_id=sku_id, version=row.version, snapshot=present(row), created_by=user['id']))
    return {'sku_id': sku_id, 'version': row.version}
