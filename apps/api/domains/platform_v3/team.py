"""Team projections and adapters over core writers; no external integrations."""
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, Query, Response
from ...security import db_session, require
from ...services import platform_team as service, group_chats as groups, chat_messages, processes_v2 as processes
from ...services.audit import log
from ...chat_schemas import CreateChat, SendMessage
from .. import discussions, knowledge, process_maps, process_raci
from ..group_chats import commit
from .ops_common import private_response, whole_assortment
from .team_schemas import TeamData, TeamPeople, TeamRoleEdit

router = APIRouter(prefix='/team', tags=['platform-team'], dependencies=[Depends(require('team.read')), Depends(whole_assortment), Depends(private_response)])


@router.get('/people', response_model=TeamPeople)
def people(week: date | None = Query(None, ge=date(2000, 1, 3), le=date(2099, 12, 1)), workload: bool = False, user=Depends(require('tasks.read')), db=Depends(db_session)):
    from ...services.recurring_v2 import today
    return service.people(db, user, week or today(), workload=workload)


@router.get('/knowledge', response_model=TeamData)
def articles(q: str = Query('', max_length=120), user=Depends(require('tasks.read')), db=Depends(db_session)):
    return {'data': {'items': service.knowledge_rows(db, user, q.strip())}}


@router.get('/knowledge/{identity}', response_model=TeamData)
def article(identity: str, user=Depends(require('tasks.read')), db=Depends(db_session)):
    document = knowledge.visible_document(db, identity, user)
    row = knowledge.current(db, document)
    return {'data': knowledge.detail(identity, row.id, Response(), user, db)}


@router.get('/processes', response_model=TeamData)
def process_list(user=Depends(require('tasks.read')), db=Depends(db_session)):
    return {'data': service.processes(db, user)}


@router.post('/processes', response_model=TeamData, status_code=201)
def create_process(body: processes.ProcessInput, user=Depends(require('team.write')), db=Depends(db_session)):
    row = processes.create(db, user, body)
    db.commit()
    return {'data': {'id': row.id, 'version': row.version}}


@router.put('/processes/{identity}', response_model=TeamData)
def edit_process(identity: str, body: processes.ProcessEdit, user=Depends(require('team.write')), db=Depends(db_session)):
    row = processes.edit(db, user, identity, body)
    db.commit()
    return {'data': {'id': row.id, 'version': row.version}}


@router.post('/process-runs/{identity}/steps/{step}/results', response_model=TeamData)
def record_result(identity: str, step: str, body: processes.ResultInput, user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = processes.record_result(db, user, identity, step, body)
    db.commit()
    return {'data': result}


@router.post('/processes/{identity}/runs', response_model=TeamData, status_code=201)
def launch_process(identity: str, body: processes.RunInput, user=Depends(require('tasks.write')), db=Depends(db_session)):
    run = processes.launch(db, user, identity, body)
    db.commit()
    return {'data': {'id': run.id, 'version': run.version}}


@router.post('/process-runs/{identity}/cancel', response_model=TeamData)
def cancel_run(identity: str, body: processes.RunCancel, user=Depends(require('tasks.write')), db=Depends(db_session)):
    run = processes.cancel(db, user, identity, body)
    db.commit()
    return {'data': {'id': run.id, 'version': run.version}}


@router.get('/maps', response_model=TeamData)
def maps(user=Depends(require('tasks.read')), db=Depends(db_session)):
    return {'data': process_maps.listing(Response(), user, db)}


@router.get('/maps/{identity}', response_model=TeamData)
def map_detail(identity: str, user=Depends(require('tasks.read')), db=Depends(db_session)):
    return {'data': process_maps.detail(identity, Response(), user, db)}


@router.post('/maps/{identity}/versions', response_model=TeamData)
def map_edit(identity: str, body: process_maps.Append, user=Depends(require('automation.write')), db=Depends(db_session)):
    return {'data': process_maps.append(identity, body, user, db)}


@router.get('/maps/{identity}/versions/{number}/raci', response_model=TeamData)
def raci(identity: str, number: int, user=Depends(require('tasks.read')), db=Depends(db_session)):
    return {'data': process_raci.read_source(identity, number, Response(), user, db)}


@router.post('/maps/{identity}/versions/{number}/raci', response_model=TeamData, status_code=201)
def save_raci(identity: str, number: int, body: process_raci.Record, user=Depends(require('automation.write')), db=Depends(db_session)):
    from ...services import process_raci as core
    row, unchanged = core.record(db, user, identity, number, body.model_dump(mode='json'))
    if not unchanged:
        log(db, user, 'process.raci_recorded', {'map_id': identity, 'revision_id': row.id, 'revision': row.revision})
    db.commit()
    return {'data': {**core.metadata(row, core.source(db, user, identity, number)), 'unchanged': unchanged}}


@router.get('/chats', response_model=TeamData)
def chats(q: str = Query('', max_length=120), offset: int = Query(0, ge=0, le=100000), user=Depends(require('tasks.read')), db=Depends(db_session)):
    return {'data': groups.listing(db, user, q, 'all' if groups.leader(user) else 'mine', False, offset)}


@router.post('/chats', response_model=TeamData, status_code=201)
def create_chat(body: CreateChat, user=Depends(require('tasks.write')), db=Depends(db_session)):
    return {'data': commit(db, lambda: groups.create(db, user, body))}


@router.get('/chats/{identity}', response_model=TeamData)
def chat(identity: str, user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, _ = groups.access(db, user, identity)
    return {'data': groups.detail(db, user, row)}


@router.get('/chats/{identity}/messages', response_model=TeamData)
def messages(identity: str, before_seq: int | None = Query(None, ge=1), user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, _ = groups.access(db, user, identity)
    return {'data': chat_messages.history(db, user, row, before_seq)}


@router.post('/chats/{identity}/messages', response_model=TeamData, status_code=201)
def send(identity: str, body: SendMessage, user=Depends(require('tasks.write')), db=Depends(db_session)):
    row, employee = groups.access(db, user, identity, lock=True)
    service.validate_references(db, user, body.text, row.id)
    return {'data': commit(db, lambda: chat_messages.send(db, user, row, employee, body))}


@router.get('/discussions/{kind}/{identity}', response_model=TeamData)
def discussion(kind: Literal['task', 'product', 'approval'], identity: str, before: str | None = Query(None, max_length=128), user=Depends(require('tasks.read')), db=Depends(db_session)):
    return {'data': discussions.messages(kind, identity, Response(), before, user, db)}


@router.post('/discussions/{kind}/{identity}', response_model=TeamData, status_code=201)
def discuss(kind: Literal['task', 'product', 'approval'], identity: str, body: discussions.NewMessage, user=Depends(require('tasks.write')), db=Depends(db_session)):
    service.validate_references(db, user, body.text)
    return {'data': discussions.send(kind, identity, body, user, db)}


@router.put('/people/{identity}/roles', response_model=TeamData)
def assign_roles(identity: str, body: 'TeamRoleEdit', user=Depends(require('team.write')), db=Depends(db_session)):
    from ...workspace_models import Employee
    from ...services.operations import owned
    from ..team import EmployeeEdit, employee_edit
    person = owned(db, Employee, identity, user['tenant_id'])
    result = employee_edit(identity, EmployeeEdit(name=person.name, subject=person.subject, roles=body.roles,
                           version=body.version, active=person.active), user, db)
    return {'data': result}
