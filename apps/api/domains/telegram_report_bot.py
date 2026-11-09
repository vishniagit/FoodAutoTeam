"""Authenticated portal bootstrap for the private Telegram report menu."""
from fastapi import APIRouter, Depends, Response
from ..security import db_session, require
from ..services import telegram_report_bot as service

router=APIRouter(prefix='/v2/settings/telegram-report/bot',tags=['telegram-reports'])


@router.get('')
def status(response:Response,user=Depends(require('team.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.status(db,user)


@router.post('/link')
def link(response:Response,user=Depends(require('team.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    value=service.issue_link(db,user);db.commit();return value


@router.post('/revoke')
def revoke(response:Response,user=Depends(require('team.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    value=service.revoke(db,user);db.commit();return value
