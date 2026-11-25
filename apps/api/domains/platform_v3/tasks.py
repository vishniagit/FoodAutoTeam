"""Task list, board, calendar and atomic task edits."""
import calendar
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from ...security import db_session, require
from ...services import platform_tasks as service, platform_core as core
from ...services.customization import parse_value_filters
from . import core_schemas as s

from .tasks_approvals import router as approvals_router
from ...services import task_collaboration as collaboration, task_mentions
from ..workspace_v2 import ScheduleInput

router = APIRouter(prefix='/tasks', tags=['platform-tasks'])
# Register static /approval-templates before /{identity}.
router.include_router(approvals_router)


def filters(scope: Literal['mine', 'team'] = 'team', role: str = Query('', max_length=40), source: str = Query('', max_length=60),
            assignee_id: str = Query('', max_length=100), overdue: bool = False,
            status: Literal['active', 'all', 'open', 'in_progress', 'waiting', 'done', 'cancelled'] = 'active',
            q: str = Query('', max_length=120), due_from: date | None = None, due_until: date | None = None,
            preset: Literal['inbox', 'today', 'upcoming', 'undated', 'all', 'team'] = 'all',
            sort: Literal['due', 'priority', 'newest'] = 'due', cursor: str | None = Query(None, max_length=2048),
            limit: int = Query(50, ge=1, le=200),
            only_attention: bool = False, custom_filters: str = Query('[]', max_length=20000),
            view: Literal['all', 'mine', 'approvals_mine', 'approvals_sent'] = 'all', type_code: str = Query('', max_length=40)):
    return dict(scope=scope, role=role, source=source, assignee_id=assignee_id, overdue=overdue, status=status, q=q, due_from=due_from, due_until=due_until, preset=preset,
                sort=sort, cursor=cursor, limit=limit, view=view, type_code=type_code,
                only_attention=only_attention, custom_filters=parse_value_filters(custom_filters))


@router.get('', response_model=s.TaskRegistryPage)
def listing(options=Depends(filters), user=Depends(require('tasks.read')), db=Depends(db_session)):
    return service.listing(db, user, **options)


@router.get('/board', response_model=s.TaskBoard)
def board(options=Depends(filters), user=Depends(require('tasks.read')), db=Depends(db_session)):
    if options['cursor']: raise HTTPException(422, 'Курсор колонки используется в /v3/tasks с её статусом')
    statuses = ['open', 'in_progress', 'waiting', 'done', 'cancelled']
    if options['status'] == 'active': statuses = statuses[:3]
    elif options['status'] != 'all': statuses = [options['status']]
    return {'columns': [{'status': status, **service.listing(db, user, **{**options, 'status': status})} for status in statuses]}


@router.get('/filters', response_model=s.TaskFilters)
def filter_options(user=Depends(require('tasks.read')), db=Depends(db_session)):
    return service.filter_options(db, user)


@router.get('/calendar', response_model=s.TaskCalendar)
def task_calendar(month: str = Query(pattern=r'^\d{4}-\d{2}$'), options=Depends(filters),
                  user=Depends(require('tasks.read')), db=Depends(db_session)):
    try:
        start = date.fromisoformat(month+'-01')
        end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
    except ValueError: raise HTTPException(422, 'Неверный месяц') from None
    from ...services.committee_views import calendar_events
    events = calendar_events(db, user, start, end)
    return {'month': month, 'events': events, **service.listing(db, user, **{**options, 'due_from': start, 'due_until': end})}


@router.post('', response_model=s.TaskDetail, status_code=201)
def create(body: s.TaskCreate, user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = service.create(db, user, body); db.commit(); return result


@router.get('/{identity}', response_model=s.TaskDetail)
def detail(identity: str, user=Depends(require('tasks.read')), db=Depends(db_session)):
    core.authorize(user, 'tasks.read')
    return service.detail(db, user, service.get(db, user, identity))


@router.patch('/{identity}', response_model=s.TaskDetail)
def patch(identity: str, body: s.TaskPatch, user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = service.patch(db, user, identity, body); db.commit(); return result


@router.post('/{identity}/transition', response_model=s.TaskDetail)
def transition(identity: str, body: s.TaskTransition, user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = service.patch(db, user, identity, s.TaskPatch(**body.model_dump())); db.commit(); return result


@router.post('/{identity}/comments', response_model=s.CommentResult, status_code=201)
def comment(identity: str, body: s.CommentCreate, user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = service.comment(db, user, identity, body); db.commit(); return result


@router.get('/{identity}/mention-people', response_model=s.MentionPeople)
def mention_people(identity: str, user=Depends(require('tasks.read')), db=Depends(db_session)):
    return task_mentions.visible_people(db, user, service.get(db, user, identity))


@router.patch('/{identity}/comments/{comment_id}', response_model=s.CommentResult)
def edit_comment(identity: str, comment_id: str, body: s.CommentCreate, user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = task_mentions.edit_comment(db, user, identity, comment_id, body); db.commit(); return result


@router.post('/{identity}/dependencies', response_model=s.TaskDetail)
def dependency(identity: str, body: s.DependencyInput, user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = collaboration.dependency(db, user, identity, body); db.commit(); return result


@router.post('/{identity}/dependencies/remove', response_model=s.TaskDetail)
def remove_dependency(identity: str, body: s.DependencyInput, user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = collaboration.dependency(db, user, identity, body, remove=True); db.commit(); return result


@router.post('/{identity}/subtasks/close-all', response_model=s.TaskDetail)
def close_subtasks(identity: str, body: s.TaskVersion, user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = collaboration.close_all(db, user, identity, body); db.commit(); return result


@router.post('/{identity}/checklist/convert', response_model=s.TaskDetail, status_code=201)
def convert(identity: str, body: s.SubtaskConvert, user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = collaboration.convert(db, user, identity, body); db.commit(); return result


@router.put('/{identity}/repeat', response_model=s.TaskDetail)
def repeat(identity: str, body: ScheduleInput, version: int = Query(ge=1), schedule_version: int | None = Query(None, ge=1), user=Depends(require('tasks.write')), db=Depends(db_session)):
    task = collaboration.writable(db, user, identity, version)
    current = collaboration.series(db, task)
    if current and schedule_version != current["version"]: raise HTTPException(409, "Серия изменилась. Обновите страницу")
    collaboration.repeat(db, user, task, body)
    result = service.detail(db, user, task); db.commit(); return result
