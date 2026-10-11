"""Unregistered declaration routes; mounted API actor remains unchanged."""
from fastapi import APIRouter,Depends,Query,Path,Response,HTTPException
from typing import Annotated
from sqlalchemy import select
from sqlalchemy.orm import load_only
from sqlalchemy.exc import IntegrityError
from ..security import actor,db_session
from ..access_policy_models import AccessPolicyEvidence as Evidence
from ..services import access_policy_runtime as service,access_policy as pure
from .paged_lists import page
router=APIRouter(prefix='/access-policies',tags=['access-policy-preparation'])
Subject=Annotated[str,Path(pattern='^[a-f0-9]{64}$')]
@router.get('/me')
def preview(response:Response,user=Depends(actor),db=Depends(db_session)):
    context=service.resolve(db,user);response.headers['Cache-Control']='no-store'
    return {'policy_state':context.policy_state,'policy_version':context.policy_version,'policy_hash':context.policy_hash,'calculated_permissions':sorted(context.permissions),'blocked':context.blocked,'row_scope_active':False,'mounted_actor_changed':user.get('_access_context') is not None}
@router.get('/catalog')
def codes(response:Response,user=Depends(actor),db=Depends(db_session)):
    service.management(db,user);response.headers['Cache-Control']='no-store'
    return {'permission_codes':sorted(pure.CODES),'management_authority':'verified_admin_and_effective_team.write','employee_roles_are_not_authority':True,'row_scope_active':False}
@router.post('/subject-reference')
def subject_reference(body:service.SourceInput,response:Response,user=Depends(actor),db=Depends(db_session)):
    service.management(db,user);hashed,source=service.source(db,user,body);response.headers['Cache-Control']='no-store'
    return {'subject_hash':hashed,'identity_source':source,'pseudonymous_not_anonymous':True,'row_scope_active':False}
@router.get('/{subject}')
def current(subject:Subject,response:Response,user=Depends(actor),db=Depends(db_session)):
    service.management(db,user);row=service.owned(db,user,subject);response.headers['Cache-Control']='no-store'
    return {'policy':service.payload(row) if row else None,'version':row.version if row else 0,'state':'configured' if row else 'legacy_default','row_scope_active':False}
@router.put('/{subject}')
def save(subject:Subject,body:service.Input,response:Response,user=Depends(actor),db=Depends(db_session)):
    try:row,unchanged=service.save(db,user,subject,body);db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Политика или UUID уже зарегистрированы') from None
    except Exception:db.rollback();raise
    response.headers['Cache-Control']='no-store';return {**service.present(row),'unchanged':unchanged}
@router.get('/{subject}/history')
def history(subject:Subject,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(actor),db=Depends(db_session)):
    context=service.management(db,user);row=service.owned(db,user,subject)
    if row is None:raise HTTPException(404,'Политика не зарегистрирована')
    query=select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.policy_id==row.id).options(load_only(Evidence.id,Evidence.policy_id,Evidence.subject_hash,Evidence.version,Evidence.created_at,raiseload=True))
    return page(db,user,'access-policy-history',query,Evidence,{'subject_hash':subject,'management_policy_hash':context.policy_hash},limit,cursor,lambda rows:[{key:getattr(row,key) for key in ('id','policy_id','subject_hash','version','created_at')}|{'immutable':True,'integrity_checked':False} for row in rows],response)
@router.get('/evidence/{identity}')
def exact(identity:str,response:Response,user=Depends(actor),db=Depends(db_session)):
    service.management(db,user);row=service.exact_evidence(db,user,identity);response.headers['Cache-Control']='no-store';return service.present(row)
