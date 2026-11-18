"""P22: bounded adapters to the existing discovery, design and file domains.

Writers, CAS, idempotency and ACLs are the core endpoints themselves. No worker
or external provider is invoked by discovery admission; packaging uses only the
existing Codex request runner, never the separate API-key image provider.
"""
from ...security import effective_roles
from typing import Any
from types import SimpleNamespace
from fastapi import APIRouter, Depends, HTTPException, Response, Query
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from ...security import actor, db_session, require
from ...attachment_models import Attachment
from ...services import attachments as files, packaging as label_service
from ...services.operations import claim
from ...services.audit import log
from .. import attachments, discovery, discovery_selection, radar, competition, packaging, packaging_ai, packaging_preview, design, group_chats
from .ops_common import private_response, whole_assortment

router = APIRouter(dependencies=[Depends(private_response)])


def expose(source, old_prefix, new_prefix, allowed):
    for route in source.routes:
        tail = route.path.removeprefix(old_prefix)
        if tail not in allowed: continue
        router.add_api_route(new_prefix + tail, route.endpoint, methods=sorted(route.methods),
            response_model=(Record if new_prefix == '/packaging/labels' and tail == '' and 'POST' in route.methods else allowed[tail]), status_code=route.status_code,
            dependencies=[Depends(whole_assortment)], tags=['platform-files-research'])


Record = dict[str, Any]
expose(discovery.router, '/v2/discovery', '/new-products/discovery', {p: Record for p in (
    '', '/settings', '/searches', '/searches/{identity}', '/searches/{identity}/cancel',
    '/manual', '/candidates/{identity}', '/saved', '/saved/{identity}')})
expose(discovery_selection.router, '/v2/discovery', '/new-products/discovery', {p: Record for p in (
    '/candidates/{identity}/assessment-preview', '/candidates/{identity}/assessments', '/candidates/{identity}/idea')})
expose(radar.router, '/ideas/radar', '/new-products/radar', {'': Record, '/config': Record})
expose(competition.router, '/competition', '/new-products/competition', {p: Record for p in (
    '', '/watches', '/watches/{identity}', '/watches/{identity}/observations', '/watches/{identity}/history')})
expose(packaging.router, '/packaging', '/packaging/labels', {
    '': list[Record], '/{identity}': Record, '/{identity}/approve': Record, '/{identity}/svg': None})
expose(packaging_ai.router, '/design/packaging-ai', '/packaging/ai', {p: (None if p.endswith('/package') else Record) for p in (
    '/brief', '/status', '/codex/requests', '/codex/requests/{request_id}',
    '/codex/requests/{request_id}/run', '/projects/{project_id}/package')})
expose(packaging_preview.router, '/packaging-preview', '/packaging/preview', {'': Record, '/pdf': None})
expose(design.router, '/design', '/packaging/design', {'/projects/{project_id}': Record, '/assets/{asset_id}/image': None})
expose(group_chats.router, '/v2/chats', '/team/chats', {
    '/{chat_id}/files': Record, '/{chat_id}/files/{file_id}': None,
    '/{chat_id}/messages/{message_id}': Record})


@router.get('/packaging/source/{sku_id}', response_model=Record, dependencies=[Depends(whole_assortment)])
def packaging_source(sku_id: str, user=Depends(require('design.read')), db=Depends(db_session)):
    return label_service.source(db, user['tenant_id'], sku_id)


@router.get('/packaging/ai/history', response_model=Record, dependencies=[Depends(whole_assortment)])
def packaging_history(response: Response, sku_id: str = Query(min_length=1, max_length=100),
                      offset: int = Query(0, ge=0, le=10000), limit: int = Query(6, ge=1, le=25),
                      kind: Literal['packaging', 'product_card'] = 'packaging',
                      user=Depends(require('design.read')), db=Depends(db_session)):
    from ...services.platform_packaging import enrich
    value = packaging_ai.history(response, sku_id, offset, limit, kind, user, db)
    return {**value, 'items': enrich(db, user['tenant_id'], value['items'])}


class FileItem(BaseModel):
    id: str
    file_name: str
    mime_type: str
    size: int
    creator: str
    can_delete: bool


class FileList(BaseModel):
    object_version: int
    can_upload: bool
    max_bytes: int
    types: dict[str, tuple[str, ...]]
    attachments: list[FileItem]


def can_delete(db, user, item):
    if item.object_type not in {'task', 'product', 'approval', 'discussion_message'}: return False
    try: files.parent(db, user, item.object_type, item.object_id, write=True)
    except HTTPException: return False
    return item.creator == user['id'] or bool(effective_roles(user) & {'head', 'admin'})


@router.get('/files/{attachment_id}/download')
def file_download(attachment_id: str, inline: bool = False, user=Depends(actor), db=Depends(db_session)):
    return attachments.download(attachment_id, inline, user, db)


@router.get('/files/{object_type}/{object_id}', response_model=FileList)
def file_list(object_type: str, object_id: str, user=Depends(actor), db=Depends(db_session)):
    value = attachments.list_attachments(object_type, object_id, Response(), user, db)
    return {**value, 'max_bytes': files.MAX_BYTES, 'types': files.EXTENSIONS,
        'attachments': [{**item, 'can_delete': can_delete(db, user, SimpleNamespace(**item))} for item in value['attachments']]}


@router.post('/files/{object_type}/{object_id}', response_model=Record, status_code=201)
def file_upload(object_type: str, object_id: str, body: attachments.Upload, response: Response, user=Depends(actor), db=Depends(db_session)):
    return attachments.upload(object_type, object_id, body, response, user, db)


class DeleteFile(BaseModel):
    model_config = ConfigDict(extra='forbid')
    object_version: int = Field(ge=1)


@router.delete('/files/{attachment_id}', response_model=Record)
def file_delete(attachment_id: str, body: DeleteFile, user=Depends(actor), db=Depends(db_session)):
    item = db.scalar(select(Attachment).where(Attachment.id == attachment_id, Attachment.tenant_id == user['tenant_id']))
    if not item: raise HTTPException(404, 'Вложение не найдено')
    row = files.parent(db, user, item.object_type, item.object_id, write=True)
    if not can_delete(db, user, item): raise HTTPException(403, 'Удаление вложения недоступно')
    claim(db, row, body.object_version)
    log(db, user, 'attachment.deleted', {'id': item.id, 'object_type': item.object_type, 'object_id': item.object_id, 'sha256': item.sha256})
    db.delete(item); db.commit()
    return {'parent_version': row.version}
