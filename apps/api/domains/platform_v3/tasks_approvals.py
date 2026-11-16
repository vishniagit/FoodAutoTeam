"""Ordered approval chains. Static template routes precede task identities."""
from fastapi import APIRouter, Depends
from ...security import db_session, require
from ...services import task_approvals as service
from . import core_schemas as core
from . import tasks_approval_schemas as s

router = APIRouter(tags=['platform-task-approvals'])


@router.get('/approval-templates', response_model=list[s.TaskApprovalTemplateView])
def templates(user=Depends(require('tasks.read')), db=Depends(db_session)):
    return service.templates(db, user)


@router.post('/approval-templates', response_model=s.TaskApprovalTemplateView, status_code=201)
def create_template(body: s.TaskApprovalTemplateInput, user=Depends(require('tasks.read')), db=Depends(db_session)):
    result = service.save_template(db, user, body); db.commit(); return result


@router.patch('/approval-templates', response_model=s.TaskApprovalTemplateView)
def patch_template(body: s.TaskApprovalTemplatePatch, user=Depends(require('tasks.read')), db=Depends(db_session)):
    result = service.save_template(db, user, body); db.commit(); return result


@router.post('/{identity}/approval', response_model=core.TaskDetail)
def start(identity: str, body: s.TaskApprovalStart, user=Depends(require('tasks.read')), db=Depends(db_session)):
    result = service.start(db, user, identity, body); db.commit(); return result


@router.post('/{identity}/approval/{step_id}/decision', response_model=core.TaskDetail)
def decide(identity: str, step_id: str, body: s.TaskApprovalDecision, user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = service.decide(db, user, identity, step_id, body); db.commit(); return result
