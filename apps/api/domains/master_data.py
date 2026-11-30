from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from ..models import SKU
from ..workspace_models import BundleComponent
from ..services.audit import log
from ..services.operations import owned

router = APIRouter(prefix='/master-data', tags=['master-data'])


class LinkInput(BaseModel):
    sku_id: str
    system: Literal['onec', 'wb', 'ozon', 'ym']
    account: str = Field(min_length=1, max_length=100)
    external_id: str = Field(min_length=1, max_length=120)


class ComponentInput(BaseModel):
    component_id: str
    quantity: int = Field(ge=1, le=10000)


class BundleInput(BaseModel):
    components: list[ComponentInput] = Field(max_length=100)


def save_bundle(sku_id, body, user, db, *, commit=True, audit_context=None):
    owned(db, SKU, sku_id, user['tenant_id'])
    from ..warehouse_stock_models import FulfillmentDecision
    if db.scalar(select(FulfillmentDecision.id).where(FulfillmentDecision.tenant_id == user['tenant_id'],
            FulfillmentDecision.kind == 'kit', FulfillmentDecision.proposal['sku_id'].as_string() == sku_id)):
        raise HTTPException(409, 'Измените состав на экране «Сопоставление фулфилмента», чтобы сохранить подтверждение и историю')
    if len({c.component_id for c in body.components}) != len(body.components): raise HTTPException(422, 'Повтор компонента')
    graph = {}
    for row in db.scalars(select(BundleComponent).where(BundleComponent.tenant_id == user['tenant_id'])):
        graph.setdefault(row.bundle_id, set()).add(row.component_id)
    graph[sku_id] = {c.component_id for c in body.components}
    def cycle(node, path):
        if node in path: return True
        return any(cycle(child, path | {node}) for child in graph.get(node, set()))
    if cycle(sku_id, set()): raise HTTPException(422, 'Комплект не может содержать себя прямо или через другой комплект')
    for c in body.components: owned(db, SKU, c.component_id, user['tenant_id'])
    db.execute(delete(BundleComponent).where(BundleComponent.tenant_id == user['tenant_id'], BundleComponent.bundle_id == sku_id))
    for c in body.components: db.add(BundleComponent(tenant_id=user['tenant_id'], bundle_id=sku_id, **c.model_dump()))
    log(db, user, 'sku.bundle_updated', {'sku_id': sku_id, **body.model_dump(), **(audit_context or {})})
    if commit:
        db.commit()
    return {'ok': True}
