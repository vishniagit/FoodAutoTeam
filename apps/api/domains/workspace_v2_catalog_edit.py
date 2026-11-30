"""Workspace product data and bundle write contracts."""
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from ..security import db_session, require
from ..models import SKU
from ..services.operations import claim
from ..services.audit import log
from .workspace_v2_router import router


class ProductEdit(BaseModel):
    version:int=Field(ge=1)
    name:str=Field(min_length=3,max_length=200)
    category:str=Field(min_length=2,max_length=100)
    brand:str=Field(default='',max_length=120)
    is_bundle:bool=False
    ean:str|None=Field(default=None,max_length=32)


@router.patch('/products/{sku_id}/data')
def edit_product(sku_id:str,body:ProductEdit,user=Depends(require('catalog.write')),db=Depends(db_session)):
    return update_product_data(sku_id, body, user, db)


def update_product_data(sku_id, body, user, db, *, commit=True, audit_context=None, matrix_edit=False):
    from .catalog import invalidate_approvals
    sku=db.scalar(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id).with_for_update())
    if not sku:raise HTTPException(404,'Товар не найден')
    if sku.version!=body.version:raise HTTPException(409,'Карточка изменилась. Обновите данные')
    from ..workspace_v2_models import WorkspaceProductDetail
    detail=db.scalar(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id==user['tenant_id'],WorkspaceProductDetail.sku_id==sku_id))
    values={'name': body.name} if matrix_edit else body.model_dump(exclude={'version','is_bundle','ean'})
    if 'ean' in body.model_fields_set:
        from .catalog import ProductFields
        try:values['ean']=ProductFields.validate_ean((body.ean or '').strip()) or None
        except ValueError as error:raise HTTPException(422,str(error)) from None
        other=values['ean'] and db.scalar(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.ean==values['ean'],SKU.id!=sku_id))
        if other:raise HTTPException(409,f'Этот штрихкод уже у товара {other.code} · {other.name}')
    for key in values.keys() & {'name', 'category', 'brand'}:
        values[key]=values[key].strip()
        if len(values[key])<{'name':3,'category':2,'brand':0}[key]:raise HTTPException(422,'Заполните обязательные поля')
    changes={k:{'before':getattr(sku,k),'after':v} for k,v in values.items() if getattr(sku,k)!=v}
    if not matrix_edit and body.is_bundle!=(detail.is_bundle if detail else False):
        from ..warehouse_stock_models import FulfillmentDecision
        if db.scalar(select(FulfillmentDecision.id).where(FulfillmentDecision.tenant_id==user['tenant_id'],
                FulfillmentDecision.kind=='kit',FulfillmentDecision.proposal['sku_id'].as_string()==sku_id)):
            raise HTTPException(409,'Измените состав на экране «Сопоставление фулфилмента»')
        changes['is_bundle']={'before':detail.is_bundle if detail else False,'after':body.is_bundle}
    if changes:
        claim(db,sku,body.version)
        if not matrix_edit:
            if detail:detail.is_bundle=body.is_bundle
            else:db.add(WorkspaceProductDetail(tenant_id=user['tenant_id'],sku_id=sku_id,is_bundle=body.is_bundle))
        for key,value in values.items():setattr(sku,key,value)
        invalidate_approvals(db,sku,user)
        log(db,user,'catalog.updated',{'id':sku.id,'changes':changes,**(audit_context or {})})
    if commit:
        db.commit()
    return {'id':sku.id,'version':sku.version}


class BundleEdit(BaseModel):
    version:int=Field(ge=1)
    components:list[dict]=Field(max_length=100)


@router.put('/products/{sku_id}/bundle')
def edit_bundle(sku_id:str,body:BundleEdit,user=Depends(require('catalog.write')),db=Depends(db_session)):
    return update_product_bundle(sku_id, body, user, db)


def update_product_bundle(sku_id, body, user, db, *, commit=True, audit_context=None):
    from .master_data import BundleInput, save_bundle
    from pydantic import ValidationError
    sku=db.scalar(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id).with_for_update())
    if not sku:raise HTTPException(404,'Товар не найден')
    if sku.version!=body.version:raise HTTPException(409,'Состав изменился. Обновите карточку')
    try:validated=BundleInput(components=body.components)
    except ValidationError:raise HTTPException(422,'Проверьте товары и количества в составе')
    from ..workspace_v2_models import WorkspaceProductDetail
    claim(db,sku,body.version)
    detail=db.scalar(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id==user['tenant_id'],WorkspaceProductDetail.sku_id==sku_id))
    if detail:detail.is_bundle=bool(body.components)
    else:db.add(WorkspaceProductDetail(tenant_id=user['tenant_id'],sku_id=sku_id,is_bundle=bool(body.components)))
    return save_bundle(sku_id, validated, user, db, commit=commit, audit_context=audit_context)
