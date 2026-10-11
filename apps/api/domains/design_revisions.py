"""Read-only captured design history; no reconstruction or implicit capture."""
from typing import Annotated
from fastapi import APIRouter,Depends,HTTPException,Path,Query,Response
from sqlalchemy import and_,case,or_,select
from ..design_revision_models import DesignProjectRevision as Revision
from ..workspace_models import DesignProject
from ..models import now
from ..security import db_session,permissions,require
from ..services import design_revisions as service
from ..services.pagination import Cursor,CursorError,decode,encode,fingerprint,utc

router=APIRouter(tags=['design-revisions'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]


def project_version(db,user,identity):
    result=db.scalar(select(DesignProject.version).where(DesignProject.id==identity,DesignProject.tenant_id==user['tenant_id']))
    if result is None:raise HTTPException(404,'Дизайнерский проект не найден')
    return result


@router.get('/design-revisions/projects/{project_id}/page')
def history(project_id:Identity,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('design.read')),db=Depends(db_session)):
    current=project_version(db,user,project_id)
    digest=fingerprint('design-revisions',user['tenant_id'],user['id'],user['roles'],sorted(permissions(user)),{'project_id':project_id})
    try:bookmark=decode(cursor,digest) if cursor else None
    except CursorError as error:raise HTTPException(422,str(error)) from None
    at=bookmark.as_of if bookmark else utc(now())
    query=select(*service.metadata_columns()).where(Revision.tenant_id==user['tenant_id'],Revision.project_id==project_id,Revision.captured_at<=at)
    if bookmark:query=query.where(or_(Revision.captured_at<bookmark.created_at,and_(Revision.captured_at==bookmark.created_at,Revision.id<bookmark.identity)))
    rows=db.execute(query.order_by(Revision.captured_at.desc(),Revision.id.desc()).limit(limit+1)).mappings().all()
    more=len(rows)>limit;rows=rows[:limit]
    next_cursor=encode(Cursor(utc(rows[-1]['captured_at']),rows[-1]['id'],at,digest)) if more else None
    response.headers['Cache-Control']='no-store'
    exists=bool(rows) or db.scalar(select(Revision.id).where(Revision.tenant_id==user['tenant_id'],Revision.project_id==project_id).limit(1)) is not None
    return {'items':[service.metadata(row) for row in rows],'next_cursor':next_cursor,'has_more':more,'limit':limit,'as_of':at.isoformat(),
        'current_project_version':current,'history_state':'recorded' if exists else 'no_captured_history',
        'coverage':'captured_cas_versions_only_legacy_not_reconstructed','cursor_signed':False}


@router.get('/design-revisions/projects/{project_id}/{revision_id}')
def detail(project_id:Identity,revision_id:Identity,response:Response,user=Depends(require('design.read')),db=Depends(db_session)):
    project_version(db,user,project_id)
    # CASE prevents corrupt legacy JSON from being transferred without a byte bound.
    columns=[Revision.tenant_id,*service.metadata_columns()]
    columns.append(case((service.snapshot_size(db)<=service.MAX_SNAPSHOT_BYTES,Revision.snapshot),else_=None).label('snapshot'))
    found=db.execute(select(*columns).where(Revision.tenant_id==user['tenant_id'],Revision.project_id==project_id,Revision.id==revision_id)).mappings().first()
    if found is None:raise HTTPException(404,'Версия дизайна не найдена')
    from types import SimpleNamespace
    row=SimpleNamespace(**found)
    state=service.integrity(db,row)
    value=service.metadata(found)
    value['snapshot']=row.snapshot if state=='verified' else None
    value['integrity']={'state':state,'checked':'selected_snapshot_and_predecessor_not_full_history'}
    if state!='verified':value['source_state']='unavailable'
    value['images']=service.images(db,row) if state=='verified' else {key:{'state':'not_captured','image_url':None,'verification':'tenant_sku_stored_digest_and_dimensions_only_no_blob_rehash'} for key in ('source','render')}
    response.headers['Cache-Control']='no-store'
    return value
