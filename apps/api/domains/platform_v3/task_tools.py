from ...security import effective_roles
"""P16 task rules, approvals, templates, schedules and working calendar."""
from typing import Literal
from fastapi import APIRouter, Depends, Response, Query
from ...security import db_session, require, permissions, ROLES
from ...models import Audit, now
from ...services.sla import utc
from sqlalchemy import select
from ...services import platform_task_tools as tools, recurring_v2, platform_tasks
from .. import workspace_v2_work as workspace, approvals as approval_api, business_calendar as calendar_api
from . import task_tools_schemas as s
from .tasks import filters

def private(response:Response):
    response.headers['Cache-Control']='no-store'


router = APIRouter(tags=['platform-task-tools'], dependencies=[Depends(private)])


@router.get('/tasks/tools/decision-policies', response_model=s.DecisionPolicies)
def decision_policies(response:Response, user=Depends(require('approvals.read')), db=Depends(db_session)):
    from .. import approval_policies
    return {'items':approval_policies.list_policies(response,user,db),
            'can_configure':'approvals.configure' in permissions(user)}


@router.put('/tasks/tools/decision-policies/{kind}', response_model=s.DecisionPolicy)
def save_decision_policy(kind:str, body:s.PolicyInput, response:Response,
                         user=Depends(require('approvals.configure')), db=Depends(db_session)):
    from .. import approval_policies
    return approval_policies.save_policy(kind,body,response,user,db)


@router.post('/autopilot/task-rules/{code}/run', response_model=s.SignalTaskRules)
def run_rule(code:str, user=Depends(require('automation.write')), db=Depends(db_session)):
    from ...workspace_v2_models import WorkspaceSignalRule
    from ...services import workspace_signals
    from fastapi import HTTPException
    rule = db.scalar(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id==user['tenant_id'],
        WorkspaceSignalRule.code==code).with_for_update().execution_options(populate_existing=True))
    if not rule: raise HTTPException(404, 'Сначала сохраните правило')
    if rule.mode=='disabled': raise HTTPException(422, 'Правило выключено')
    workspace_signals.run(db,rule)
    db.commit()
    return tools.rules(db,user)


@router.get('/autopilot/task-rules', response_model=s.SignalTaskRules)
def rules(user=Depends(require('tasks.read')), db=Depends(db_session)):
    return tools.rules(db, user)


@router.put('/autopilot/task-rules', response_model=s.SignalTaskRules)
def save_rule(body:s.SignalTaskRuleWrite, user=Depends(require('automation.write')), db=Depends(db_session)):
    workspace.configure(body, user, db)
    return tools.rules(db, user)


@router.post('/autopilot/task-rules/trial', response_model=s.SignalTaskRuleTrial)
def trial(body:s.SignalTaskRuleWrite, user=Depends(require('automation.write')), db=Depends(db_session)):
    return tools.trial(db, user, body)


@router.get('/autopilot/task-rules/{code}/history', response_model=s.SignalTaskRuleHistory)
def history(code:str, limit:int=Query(50,ge=1,le=200), user=Depends(require('automation.write')), db=Depends(db_session)):
    rows = db.scalars(select(Audit).where(Audit.tenant_id==user['tenant_id'], Audit.action=='workspace.rule_configured',
        Audit.detail['code'].as_string()==code).order_by(Audit.created_at.desc(),Audit.id.desc()).limit(limit))
    from ...workspace_models import Employee
    names=dict(db.execute(select(Employee.subject,Employee.name).where(Employee.tenant_id==user['tenant_id'])).all())
    return {'items':[{'id':r.id,'at':r.created_at,'actor':names.get(r.actor,r.actor),'detail':r.detail} for r in rows]}


@router.get('/tasks/tools/approvals', response_model=s.TaskApprovalList)
def approvals(scope:Literal['waiting','mine','all']='waiting', user=Depends(require('approvals.read')), db=Depends(db_session)):
    items=approval_api.approvals(user,db)
    if scope=='waiting': items=[r for r in items if r['can_decide']]
    elif scope=='mine': items=[r for r in items if r['requester']==user['id']]
    return {'items':items,'can_create':'approvals.create' in permissions(user),'routes':approval_api.templates(user,db)}


@router.post('/tasks/tools/approvals', response_model=s.TaskApprovalItem, status_code=201)
def create_approval(body:s.NewApproval, user=Depends(require('approvals.create')), db=Depends(db_session)):
    return approval_api.create_approval(body,user,db)


@router.post('/tasks/tools/approvals/{identity}/decision', response_model=s.TaskApprovalItem)
def decide(identity:str, body:s.DecisionInput, user=Depends(require('approvals.decide')), db=Depends(db_session)):
    return approval_api.decide(identity,body,user,db)


@router.get('/tasks/tools/templates', response_model=s.TaskToolsTemplates)
def templates(user=Depends(require('tasks.read')), db=Depends(db_session)):
    return tools.templates(db,user)


@router.put('/tasks/tools/templates/{code}', response_model=s.TaskToolsTemplate)
def save_template(code:str, body:s.TaskTemplateWrite, user=Depends(require('team.write')), db=Depends(db_session)):
    return tools.save_template(db,user,code,body)


@router.post('/tasks/tools/templates/{code}/create', response_model=s.TaskToolsIdentity, status_code=201)
def from_template(code:str, body:s.TaskTemplateCreate, user=Depends(require('tasks.write')), db=Depends(db_session)):
    return tools.create_from_template(db,user,code,body)


@router.get('/tasks/tools/schedules', response_model=s.RecurringTaskSchedules)
def schedules(user=Depends(require('tasks.read')), db=Depends(db_session)):
    return {**recurring_v2.listing(db,user),'roles':ROLES if recurring_v2.manager(user) else {r:ROLES[r] for r in effective_roles(user) if r in ROLES}}


@router.post('/tasks/tools/schedules', response_model=s.TaskToolsIdentity, status_code=201)
def create_schedule(body:s.ScheduleInput, user=Depends(require('tasks.write')), db=Depends(db_session)):
    return workspace.task_schedule_create(body,user,db)


@router.put('/tasks/tools/schedules/{identity}', response_model=s.TaskToolsIdentity)
def save_schedule(identity:str, body:s.ScheduleEdit, user=Depends(require('tasks.write')), db=Depends(db_session)):
    return workspace.task_schedule_edit(identity,body,user,db)


@router.get('/settings/calendar', response_model=s.WorkingCalendarResult)
def calendar(response:Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    return {**calendar_api.get_calendar(response,user,db),'can_edit':'team.write' in permissions(user)}


@router.get('/settings/calendar/preset', response_model=s.CalendarSettings)
def calendar_preset(user=Depends(require('tasks.read'))):
    return calendar_api.presentation(None)


@router.put('/settings/calendar', response_model=s.WorkingCalendarResult)
def save_calendar(body:s.CalendarSettings,response:Response,user=Depends(require('team.write')),db=Depends(db_session)):
    return {**calendar_api.save_calendar(body,response,user,db),'can_edit':True}


@router.post('/settings/calendar/preview', response_model=s.WorkingDeadlineResult)
def calendar_preview(body:s.Preview,response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    return calendar_api.preview(body,response,user,db)


@router.post('/tasks/tools/export', response_class=Response)
def export(options=Depends(filters),user=Depends(require('tasks.read')),db=Depends(db_session)):
    """All matching rows, across pages, with the same visibility and filters."""
    from ...services import xlsx_export as xl
    selected = {k: v for k, v in options.items() if k not in ('cursor', 'limit')}
    options = {**options, 'cursor': None, 'limit': 200}
    def rows():
        count = 0
        while True:
            page = platform_tasks.listing(db, user, **options)
            for row in page['items']:
                count += 1
                xl.check_rows(count)
                yield [row['title'], ROLES.get(row['role'], row['role']), row.get('assignee_name') or '',
                       row['status_name'], 'Высокий' if row['priority'] == 'high' else 'Обычный', row['source_name'],
                       xl.local_datetime(row['due_at']).replace(tzinfo=xl.ZONE) if row.get('due_at') else None,
                       xl.local_datetime(row['created_at']).replace(tzinfo=xl.ZONE) if row.get('created_at') else None]
            if not page['next_cursor']:
                break
            options['cursor'] = page['next_cursor']
    book = xl.workbook()
    headings = ['Название', 'Роль', 'Исполнитель', 'Статус', 'Приоритет', 'Источник', 'Срок МСК', 'Создано МСК']
    xl.sheet(book, 'Задачи', rows(), list(range(8)), dict(enumerate(headings)))
    period = f"{selected.get('due_from') or 'все'}_{selected.get('due_until') or 'сроки'}"
    return xl.finish(db, user, book, xl.filename('задачи', 'реестр', period),
                     [('Период', period), *selected.items()], action='platform.tasks.exported', filters=selected).response()
