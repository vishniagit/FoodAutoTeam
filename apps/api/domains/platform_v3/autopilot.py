"""Autopilot rules, ephemeral trials and P7 decision queue."""
from typing import Literal
from fastapi import APIRouter, Depends, Query
from ...security import db_session, require
from ...services import platform_autopilot as service
from ...services import autopilot_deferral
from .actions import Action, Status
from . import autopilot_schemas as s
from .ops_common import private_response

router = APIRouter(prefix='/autopilot', tags=['platform-autopilot'], dependencies=[Depends(private_response)])


@router.get('/rules', response_model=s.Rules)
def rules(user=Depends(require('autopilot.read')), db=Depends(db_session)):
    return service.rules(db, user)


@router.put('/rules/policy', response_model=s.AutopilotRule)
def save_policy(body: s.PolicySave, user=Depends(require('automation.write')), db=Depends(db_session)):
    return service.save_policy(db, user, body)


@router.put('/rules/stock', response_model=s.AutopilotRule)
def save_stock(body: s.StockSave, user=Depends(require('automation.write')), db=Depends(db_session)):
    return service.save_stock(db, user, body)


@router.post('/rules/{identity}/trial', response_model=s.Trial)
def trial(identity: str, body: s.TrialInput, user=Depends(require('autopilot.read')), db=Depends(db_session)):
    row = service.get_rule(db, user, identity, body.version)
    return service.trial(db, user, row, body.cursor)[0]


@router.post('/rules/{identity}/drafts', response_model=s.Generated, status_code=201)
def drafts(identity: str, body: s.TrialCreate, user=Depends(require('automation.write')), db=Depends(db_session)):
    row = service.get_rule(db, user, identity, body.version, lock=True)
    value = service.generate(db, user, row, body.cursor, body.preview_hash)
    db.commit()
    return value


@router.get('/decisions', response_model=s.DecisionPage)
def decisions(provider: Literal['wb', 'ozon', 'ym'] | None = None, kind: str | None = Query(None, max_length=40),
              rule_id: str | None = Query(None, max_length=100), status: Status | None = None,
              cursor: str | None = Query(None, max_length=2048), limit: int = Query(50, ge=1, le=100),
              only_attention: bool = False,
              user=Depends(require('autopilot.read')), db=Depends(db_session)):
    return service.decisions(db, user, provider=provider, kind=kind, rule_id=rule_id, status=status, cursor=cursor,
                             limit=limit, only_attention=only_attention)


@router.post('/decisions/{identity}/defer', response_model=Action)
def defer(identity: str, body: s.DeferDecision, user=Depends(require('autopilot.read')), db=Depends(db_session)):
    return autopilot_deferral.defer(db, user, identity, body)


@router.post('/decisions/{identity}/return', response_model=Action)
def return_now(identity: str, body: s.ReturnDecision, user=Depends(require('autopilot.read')), db=Depends(db_session)):
    return autopilot_deferral.return_now(db, user, identity, body.version)


@router.get('/journal/{identity}', response_model=s.Journal)
def journal(identity: str, user=Depends(require('autopilot.read')), db=Depends(db_session)):
    return service.journal(db, user, identity)


@router.get('/signals', response_model=s.SignalTasks)
def signals(cursor: str | None = Query(None, max_length=2048), limit: int = Query(50, ge=1, le=100),
            only_attention: bool = False,
            user=Depends(require('autopilot.read')), db=Depends(db_session)):
    return service.signals(db, user, cursor, limit, only_attention)
