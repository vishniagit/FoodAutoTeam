"""Cookie-authenticated SSE invalidations. Each poll releases its DB connection."""
import asyncio
import json
import time
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse
from ...ai_job_models import AIJob
from ...marketplace_work_models import MarketplaceStream
from ...models import Audit, Notification, now
from ...mp_action_models import MPAction
from ...security import actor, db_session, permissions
from ...services import notification_inbox

router = APIRouter()
POLL_SECONDS = 2.5
HEARTBEAT_SECONDS = 20


def snapshot(request, since):
    with Session(request.app.state.engine) as db:
        user = actor(request, db)  # Recheck expiry, deactivation and current ACL on every poll.
        result = []
        from ...platform_snapshot_models import PlatformReadSnapshot
        from ...services.platform_snapshots import identity, authorize
        if 'tasks.read' in permissions(user):
            from ...models import Task
            from ...services.task_visibility import query_visible_tasks
            # Entity timestamps cover every writer, including legacy UI and
            # rule generators. Visibility is rechecked before sending identifiers.
            for task in db.scalars(query_visible_tasks(user).where(Task.updated_at >= since)
                                   .order_by(Task.updated_at, Task.id)):
                result.append(('task_changed', task.id, str(task.updated_at)+':'+str(task.version),
                               {'id': task.id, 'version': task.version}))
        for row in db.execute(select(PlatformReadSnapshot.kind, PlatformReadSnapshot.key,
                PlatformReadSnapshot.params, PlatformReadSnapshot.computed_at).where(
                PlatformReadSnapshot.tenant_id == user['tenant_id'], PlatformReadSnapshot.computed_at >= since)):
            try:
                authorize(user, row.kind, row.params)
                if identity(db, user, row.kind, row.params)[0][2] != row.key:
                    continue
            except HTTPException:
                continue
            result.append(('snapshot_updated', row.kind+':'+row.key, str(row.computed_at),
                           {'kind': row.kind, 'key': row.key, 'params': row.params, 'computed_at': row.computed_at}))
        if 'mp_actions.read' in permissions(user):
            from ...services.mp_actions import visible
            for action in db.scalars(select(MPAction).where(visible(user), MPAction.updated_at >= since)
                                     .order_by(MPAction.updated_at, MPAction.id)):
                result.append(('mp_action', action.id, str(action.version),
                               {'id': action.id, 'provider': action.provider, 'kind': action.kind,
                                'status': action.status, 'version': action.version, 'batch_id': action.batch_id}))
        for job in db.scalars(select(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.requested_by == user['id'], AIJob.updated_at >= since)
                              .order_by(AIJob.updated_at, AIJob.id)):
            result.append(('ai_job', job.id, str(job.updated_at), {'id': job.id, 'status': job.status, 'attempts': job.attempts, 'finished_at': job.finished_at}))
        # Reuse object-level ACL from the personal inbox; never stream role titles blindly.
        try:
            notification_inbox.access(user)
        except HTTPException:
            pass
        else:
            for row in db.scalars(select(Notification).where(notification_inbox.visible_predicate(user), Notification.last_event_at >= since)
                                  .order_by(Notification.last_event_at, Notification.id)):
                result.append(('notification', row.id, str(row.last_event_at) + ':' + str(row.event_count),
                               {'id': row.id, 'kind': row.kind, 'event_count': row.event_count}))
        if 'integrations.read' in permissions(user):
            for stream in db.scalars(select(MarketplaceStream).where(MarketplaceStream.tenant_id == user['tenant_id'], MarketplaceStream.last_success_at >= since,
                                     or_(MarketplaceStream.kind != 'search_queries', MarketplaceStream.enabled.is_(True)))
                                     .order_by(MarketplaceStream.last_success_at, MarketplaceStream.id)):
                result.append(('sync_completed', stream.id, str(stream.last_success_at), {'id': stream.id, 'kind': stream.kind, 'last_success_at': stream.last_success_at}))
        if 'tables.read' in permissions(user):
            from ...ai_table_models import AITable
            from ...services.ai_tables import allowed, can_access
            try:
                allowed(user)
            except HTTPException:
                pass
            else:
                # Join limits candidates before loading any event. ACL is always fresh;
                # payloads contain identifiers only, never cell contents or prompts.
                for event, table in db.execute(select(Audit, AITable).join(AITable, AITable.id == Audit.detail['table_id'].as_string()).where(
                        Audit.tenant_id == user['tenant_id'], AITable.tenant_id == user['tenant_id'], Audit.action == 'table_changed',
                        Audit.created_at >= since).order_by(Audit.created_at, Audit.id)):
                    if can_access(table, user, db=db):
                        result.append(('table_changed', event.id, str(event.created_at), {**event.detail, 'actor': event.actor}))
        from ...services.platform_team import live_events
        result.extend(live_events(db, user, since))
        return result


async def events(request):
    # This is an invalidation feed, not a durable message queue. Reconnect starts
    # with ready and the client refetches its screens (documented contract).
    since = now()
    seen = {}
    yield 'event: ready\ndata: {}\n\n'
    heartbeat = time.monotonic()
    while not await request.is_disconnected():
        poll_started = now()
        try:
            rows = await run_in_threadpool(snapshot, request, since)
        except HTTPException:
            yield 'event: auth_required\ndata: {}\n\n'
            return
        for kind, identity, version, payload in rows:
            key = (kind, identity)
            if seen.get(key) != version:
                seen[key] = version
                yield 'event: ' + kind + '\ndata: ' + json.dumps(jsonable_encoder(payload), ensure_ascii=False) + '\n\n'
        # Overlap covers commits that began before the previous poll. Retain
        # only recent versions so memory does not grow with a long connection.
        from datetime import timedelta
        since = poll_started - timedelta(seconds=30)
        seen = {(kind, identity): version for kind, identity, version, _ in rows}
        if time.monotonic() - heartbeat >= HEARTBEAT_SECONDS:
            yield ': heartbeat\n\n'
            heartbeat = time.monotonic()
        await asyncio.sleep(POLL_SECONDS)


@router.get('/events', response_class=StreamingResponse, responses={200: {'content': {'text/event-stream': {'schema': {'type': 'string'}}}}})
async def stream(request: Request, user=Depends(actor), db=Depends(db_session)):
    db.close()  # Release the initial authentication transaction before streaming.
    return StreamingResponse(events(request), media_type='text/event-stream', headers={
        'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no',
    })
