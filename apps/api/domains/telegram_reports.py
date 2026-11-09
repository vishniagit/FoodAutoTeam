"""Report preferences and a local preview; no endpoint sends Telegram messages."""
from datetime import date
from html import unescape
import re

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..calculation_models import CalculationRecord as Record
from ..security import db_session, require
from ..services import telegram_report as tg, telegram_report_settings as config

router=APIRouter(prefix='/v2/settings/telegram-report',tags=['telegram-reports'])


@router.get('/presets',response_model=config.PresetCatalog)
def presets(response:Response,user=Depends(require('team.write'))):
    response.headers['Cache-Control']='no-store'
    config.authorize(user)
    return config.preset_catalog()


@router.get('')
def settings(response:Response,user=Depends(require('team.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return config.present(db,user)


@router.put('')
def save(body:config.SaveSettings,response:Response,user=Depends(require('team.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    try:
        value=config.save(db,user,body);db.commit();return value
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Настройки уже сохраняются; перечитайте текущую версию') from None


class PreviewInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    settings:config.ReportOptions
    version:int=Field(ge=0,strict=True)
    until:date|None=None


@router.post('/preview')
def preview(body:PreviewInput,response:Response,user=Depends(require('team.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    config.authorize(user)
    row=config.latest(db,user['tenant_id'])
    if body.version!=(row.snapshot['version'] if row else 0):raise HTTPException(409,'Настройки изменились; обновите версию для предпросмотра')
    actor=config.owner_actor(db,row) if row else user
    until=body.until or config.until_for(body.settings)
    from zoneinfo import ZoneInfo
    from ..models import now
    if not date(2000,1,1)<=until<now().astimezone(ZoneInfo(body.settings.timezone)).date():
        raise HTTPException(422,'Выберите завершённый отчётный день, начиная с 2000 года')
    value=tg.report(db,user['tenant_id'],until,settings=body.settings,user=actor)
    html=tg.plain_html(value)
    return {'html':html,'text':unescape(re.sub(r'<[^>]+>','',html)),
        'since':value['since'],'until':value['until'],'complete':value['complete'],
        'previous_since':value['previous_since'],'previous_until':value['previous_until'],
        'period':value['period'],'comparison_mode':value['comparison_mode'],'comparison_enabled':value['comparison_enabled'],
        'next_run_at':config.next_run(body.settings) if body.settings.enabled else None,
        'channels':[{'provider':c['provider'],'complete':c['complete'],'comparison_available':c['previous_complete']} for c in value['channels']],
        'external_messages_sent':0,'ai_calls':0}


@router.get('/history')
def history(response:Response,user=Depends(require('team.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';config.authorize(user)
    rows=list(db.scalars(select(Record).where(Record.tenant_id==user['tenant_id'],Record.kind==config.CLAIM_KIND,
        Record.snapshot['entry_kind'].as_string()=='target')
        .order_by(Record.created_at.desc(),Record.id.desc()).limit(20)))
    outcomes={r.snapshot['delivery_id']:r.snapshot for r in db.scalars(select(Record).where(Record.tenant_id==user['tenant_id'],
        Record.kind==config.RESULT_KIND,Record.snapshot['delivery_id'].as_string().in_([row.id for row in rows])))} if rows else {}
    labels=config.connection(user['tenant_id'])['destinations'];names={row['key']:row['label'] for row in labels}
    return {'items':[{'id':row.id,'until':row.snapshot['until'],'target_label':names.get(row.snapshot['target_key'],'Отключённый адресат'),
        'status':outcomes.get(row.id,{}).get('status','unknown'),'error_code':outcomes.get(row.id,{}).get('error_code'),
        'created_at':row.created_at,'complete':row.snapshot['complete']} for row in rows]}
