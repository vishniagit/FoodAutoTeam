"""Additive design reads. Existing writes and authenticated image handler remain."""
from typing import Annotated,Literal
from fastapi import APIRouter,Depends,Path,Query,Response
from sqlalchemy import select
from ..models import SKU
from ..workspace_models import BrandPreset,DesignAsset,DesignProject
from ..security import require,db_session
from ..services import design_reads as service
from ..services.search import contains_text
from .paged_lists import page,clean_search
router=APIRouter(tags=['design-read'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]
Limit=Annotated[int,Query(ge=1,le=100)]
Cursor=Annotated[str|None,Query(max_length=2048)]
Search=Annotated[str|None,Query(min_length=1,max_length=120)]
FilterID=Annotated[str|None,Query(min_length=1,max_length=100)]
Category=Annotated[str|None,Query(min_length=1,max_length=120)]

def product_filters(db,user,query,column,q,category):
    if q:query=query.where(column.in_(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],contains_text(db,(SKU.code,SKU.name),q))))
    if category is not None:query=query.where(column.in_(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.category==category)))
    return query

@router.get('/design/projects-page')
def projects(response:Response,limit:Limit=25,cursor:Cursor=None,q:Search=None,sku_id:FilterID=None,category:Category=None,status:Literal['draft','review','approved','rejected']|None=None,user=Depends(require('design.read')),db=Depends(db_session)):
    q=clean_search(q);query=service.query(DesignProject,service.PROJECT_FIELDS,user)
    if q:query=query.where(contains_text(db,(DesignProject.title,),q)|DesignProject.sku_id.in_(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],contains_text(db,(SKU.code,SKU.name),q))))
    query=product_filters(db,user,query,DesignProject.sku_id,None,category)
    if sku_id is not None:query=query.where(DesignProject.sku_id==sku_id)
    if status is not None:query=query.where(DesignProject.status==status)
    return page(db,user,'design-projects',query,DesignProject,{'q':q,'sku_id':sku_id,'category':category,'status':status},limit,cursor,lambda rows:service.project_rows(db,user,rows),response)

@router.get('/design/assets-page')
def assets(response:Response,limit:Limit=25,cursor:Cursor=None,q:Search=None,sku_id:FilterID=None,category:Category=None,kind:Literal['source','render']|None=None,user=Depends(require('design.read')),db=Depends(db_session)):
    q=clean_search(q);query=service.query(DesignAsset,service.ASSET_FIELDS,user)
    if q:query=query.where(contains_text(db,(DesignAsset.name,),q)|DesignAsset.sku_id.in_(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],contains_text(db,(SKU.code,SKU.name),q))))
    query=product_filters(db,user,query,DesignAsset.sku_id,None,category)
    if sku_id is not None:query=query.where(DesignAsset.sku_id==sku_id)
    if kind is not None:query=query.where(DesignAsset.kind==kind)
    return page(db,user,'design-assets',query,DesignAsset,{'q':q,'sku_id':sku_id,'category':category,'kind':kind},limit,cursor,lambda rows:service.asset_rows(db,user,rows),response)

@router.get('/design/presets-page')
def presets(response:Response,limit:Limit=25,cursor:Cursor=None,q:Search=None,user=Depends(require('design.read')),db=Depends(db_session)):
    q=clean_search(q);query=service.query(BrandPreset,service.PRESET_FIELDS,user)
    if q:query=query.where(contains_text(db,(BrandPreset.name,),q))
    return page(db,user,'design-presets',query,BrandPreset,{'q':q},limit,cursor,lambda rows:service.preset_rows(rows),response)

@router.get('/design-read/projects/{identity}')
def project(identity:Identity,response:Response,user=Depends(require('design.read')),db=Depends(db_session)):
    row=service.owned(db,user,DesignProject,identity,service.PROJECT_FIELDS,('brief',));response.headers['Cache-Control']='no-store';return service.project_detail(db,user,row)

@router.get('/design-read/assets/{identity}')
def asset(identity:Identity,response:Response,user=Depends(require('design.read')),db=Depends(db_session)):
    row=service.owned(db,user,DesignAsset,identity,service.ASSET_FIELDS,('rights',));response.headers['Cache-Control']='no-store';return service.bounded(service.asset_rows(db,user,[row],True)[0])

@router.get('/design-read/presets/{identity}')
def preset(identity:Identity,response:Response,user=Depends(require('design.read')),db=Depends(db_session)):
    row=service.owned(db,user,BrandPreset,identity,service.PRESET_FIELDS,('background','accent','text_color'));response.headers['Cache-Control']='no-store';return service.bounded(service.preset_rows([row],True)[0])
