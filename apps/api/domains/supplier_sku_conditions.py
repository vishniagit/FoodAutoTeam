"""Unregistered bounded operational supplier/SKU conditions API."""
from ..security import effective_roles
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Query,Response
from sqlalchemy import select
from sqlalchemy.orm import load_only
from sqlalchemy.exc import IntegrityError
from ..security import actor,db_session
from ..models import SKU
from ..workspace_models import Supplier
from ..supplier_sku_models import SupplierSKUCondition as Binding,SupplierSKUConditionHistory as History
from ..services import supplier_sku_conditions as service
from .paged_lists import page

router=APIRouter(prefix='/supplier-sku-conditions',tags=['supplier-sku-conditions'])

@router.get('/reference/{kind}/{identity}')
def reference(kind:Literal['contract','quote'],identity:str,response:Response,sku_id:str=Query(...,min_length=1,max_length=100),supplier_id:str=Query(...,min_length=1,max_length=100),user=Depends(actor),db=Depends(db_session)):
    service.authorize(user);service.parents(db,user,sku_id,supplier_id)
    source=service.reference(db,user,kind,identity,supplier_id,sku_id)
    response.headers['Cache-Control']='no-store'
    return {'kind':kind,'id':identity,'version':source.get('version'),'source_hash':service.digest(source),'basis':'registered_reference_identity_only_no_commercial_terms_verification','legal_approval':False}

@router.get('')
def listing(response:Response,sku_id:str|None=Query(None,min_length=1,max_length=100),supplier_id:str|None=Query(None,min_length=1,max_length=100),assignment:Literal['primary','reserve','unassigned']|None=None,state:Literal['active','suspended']|None=None,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(actor),db=Depends(db_session)):
    service.authorize(user)
    fields=('id','sku_id','supplier_id','version','sku_version','supplier_version','assignment','state','lead_days','moq','pack_units','effective_on','created_at','updated_at')
    query=select(Binding).options(load_only(*(getattr(Binding,key) for key in fields),raiseload=True)).where(Binding.tenant_id==user['tenant_id'])
    for key,value in [('sku_id',sku_id),('supplier_id',supplier_id),('assignment',assignment),('state',state)]:
        if value is not None:query=query.where(getattr(Binding,key)==value)
    def present(rows):
        skus={row.id:row for row in db.execute(select(SKU.id,SKU.code,SKU.name,SKU.version).where(SKU.tenant_id==user['tenant_id'],SKU.id.in_({row.sku_id for row in rows})))} if rows else {}
        suppliers={row.id:row for row in db.execute(select(Supplier.id,Supplier.name,Supplier.version).where(Supplier.tenant_id==user['tenant_id'],Supplier.id.in_({row.supplier_id for row in rows})))} if rows else {}
        return [{**{key:getattr(row,key) for key in fields if key not in ('created_at','updated_at','effective_on')},'effective_on':str(row.effective_on),'created_at':service.utc(row.created_at).isoformat(),'updated_at':service.utc(row.updated_at).isoformat(),'integrity_checked':False,'conditions_basis':'manual_sku_specific_not_supplier_defaults','sku_code':skus[row.sku_id].code if row.sku_id in skus else None,'sku_name':skus[row.sku_id].name if row.sku_id in skus else None,'supplier_name':suppliers[row.supplier_id].name if row.supplier_id in suppliers else None,'parents_available':row.sku_id in skus and row.supplier_id in suppliers} for row in rows]
    return page(db,user,'supplier-sku-conditions',query,Binding,{'sku_id':sku_id,'supplier_id':supplier_id,'assignment':assignment,'state':state},limit,cursor,present,response)

@router.get('/history/{identity}')
def evidence(identity:str,response:Response,user=Depends(actor),db=Depends(db_session)):
    service.authorize(user);row=service.bounded(db,select(History).where(History.tenant_id==user['tenant_id'],History.id==identity))
    if row is None:raise HTTPException(404,'Основание не найдено')
    response.headers['Cache-Control']='no-store';return service.evidence(db,user,row)

@router.get('/bindings/{identity}')
def detail(identity:str,response:Response,user=Depends(actor),db=Depends(db_session)):
    service.authorize(user);response.headers['Cache-Control']='no-store';return service.present(db,user,service.owned(db,user,identity))

@router.get('/bindings/{identity}/history')
def history(identity:str,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(actor),db=Depends(db_session)):
    service.authorize(user);service.owned(db,user,identity)
    fields=('id','binding_id','sku_id','supplier_id','version','action','created_at')
    query=select(History).options(load_only(*(getattr(History,key) for key in fields),raiseload=True)).where(History.tenant_id==user['tenant_id'],History.binding_id==identity)
    return page(db,user,'supplier-sku-history',query,History,{'binding_id':identity},limit,cursor,lambda rows:[{**{key:getattr(row,key) for key in fields if key!='created_at'},'created_at':service.utc(row.created_at).isoformat(),'immutable':True,'integrity_checked':False} for row in rows],response)

@router.get('/pair/{sku_id}/{supplier_id}')
def pair(sku_id:str,supplier_id:str,response:Response,user=Depends(actor),db=Depends(db_session)):
    service.authorize(user);sku,supplier=service.parents(db,user,sku_id,supplier_id)
    identity=db.scalar(select(Binding.id).where(Binding.tenant_id==user['tenant_id'],Binding.sku_id==sku_id,Binding.supplier_id==supplier_id))
    response.headers['Cache-Control']='no-store'
    return {'sku':sku,'supplier':supplier,'binding':service.present(db,user,service.owned(db,user,identity)) if identity else None,'configured':identity is not None,'may_write':'suppliers.write' in service.permissions(user) and bool(effective_roles(user)&{'buyer','head','admin'}),'supplier_defaults_used':False}

@router.put('/pair/{sku_id}/{supplier_id}')
def save(sku_id:str,supplier_id:str,body:service.Input,response:Response,user=Depends(actor),db=Depends(db_session)):
    try:result=service.save(db,user,sku_id,supplier_id,body);db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Связь, основной поставщик или ключ запроса уже заняты') from None
    except Exception:db.rollback();raise
    response.headers['Cache-Control']='no-store';return result
