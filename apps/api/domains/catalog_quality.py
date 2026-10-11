"""Manual catalog-quality point capture; no business edits or scheduler."""
from datetime import date
from fastapi import APIRouter,Depends,HTTPException,Path,Query,Request,Response
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import select
from ..security import db_session,require
from ..catalog_quality_models import CatalogQualitySnapshot
from ..services import catalog_quality_runtime as service
from .paged_lists import page

router=APIRouter(prefix='/catalog-quality',tags=['catalog-quality'])


class CaptureInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_source_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    business_date:date


@router.get('/preview')
def preview(request:Request,response:Response,user=Depends(require('quality.read')),auth_db=Depends(db_session)):
    service.finish_auth_reads(auth_db);response.headers['Cache-Control']='no-store'
    return service.preview(request.app.state.engine,user)


@router.post('/capture',status_code=201)
def capture(body:CaptureInput,request:Request,response:Response,user=Depends(require('catalog.write')),auth_db=Depends(db_session)):
    service.finish_auth_reads(auth_db);response.headers['Cache-Control']='no-store'
    return service.capture(request.app.state.engine,user,body)


@router.get('/history')
def history(request:Request,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
            user=Depends(require('quality.read')),auth_db=Depends(db_session)):
    service.finish_auth_reads(auth_db)
    with service.snapshot(request.app.state.engine) as db:
        return page(db,user,'catalog-quality-history',select(CatalogQualitySnapshot).where(CatalogQualitySnapshot.tenant_id==user['tenant_id']),
            CatalogQualitySnapshot,{},limit,cursor,lambda rows:[{'id':row.id,'captured_at':row.point['captured_at'],'business_date':row.business_date,'week_start':row.week_start,
                'state':row.state,'sku_total':row.point['sku_total'],'sku_complete':row.point['sku_complete'],'complete_pct':row.point['complete_pct'],
                'import_total':row.point['import_total'],'timezone':row.timezone} for row in rows],response)


@router.get('/weeks')
def weeks(request:Request,response:Response,weeks:int=Query(12,ge=1,le=12),user=Depends(require('quality.read')),auth_db=Depends(db_session)):
    service.finish_auth_reads(auth_db);response.headers['Cache-Control']='no-store'
    with service.snapshot(request.app.state.engine) as db:return service.weeks(db,user,weeks)


@router.get('/{identity}')
def detail(request:Request,response:Response,identity:str=Path(min_length=1,max_length=100),user=Depends(require('quality.read')),auth_db=Depends(db_session)):
    service.finish_auth_reads(auth_db);response.headers['Cache-Control']='no-store'
    with service.snapshot(request.app.state.engine) as db:
        row=db.scalar(select(CatalogQualitySnapshot).where(CatalogQualitySnapshot.tenant_id==user['tenant_id'],CatalogQualitySnapshot.id==identity))
        if row is None:raise HTTPException(404,'Снимок не найден')
        return service.represent(row)
