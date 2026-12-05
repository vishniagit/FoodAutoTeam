"""One durable claim per report/target shared by configured cron and worker.

The claim commits before sendMessage. A timeout/crash cannot trigger a blind
resend; a new schedule tick never backfills historical occurrences. Callers
must not invoke this module to preview a report.
"""
from datetime import datetime, timezone
import logging
import os
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..calculation_models import CalculationRecord as Record
from ..models import Audit, now
from . import telegram_report as tg, telegram_report_settings as config

LOGGER=logging.getLogger(__name__)
ACTION='telegram.weekly_report_sent'


def claim_id(tenant,until,target_key):
    return str(uuid5(NAMESPACE_URL,'telegram-report-delivery:'+tenant+':'+str(until)+':'+target_key))


def claim(db,tenant,row,target_key,until,report):
    identity=claim_id(tenant,until,target_key)
    prior=db.scalar(select(Record.id).where(Record.tenant_id==tenant,Record.kind==config.CLAIM_KIND,Record.id==identity))
    if prior:return None
    target=config.destinations(tenant).get(target_key)
    if target is None:raise HTTPException(409,'Адресат больше не подключён на сервере')
    # Respect successful legacy cron deliveries made before the first UI save.
    already=db.scalar(select(Audit.id).where(Audit.tenant_id==tenant,Audit.action==ACTION,
        Audit.detail['week'].as_string()==str(until),Audit.detail['chat_id'].as_string()==target).limit(1))
    if already:return None
    snapshot={'entry_kind':'target','configuration_id':row.id,'configuration_version':row.snapshot['version'],'target_key':target_key,
        'until':str(until),'since':report['since'],'status':'sending','report_hash':config.digest(report),'message_hash':config.digest(tg.plain_html(report)),
        'complete':report['complete'],'ai_comment':bool(report.get('comment')),'claimed_at':now().isoformat()}
    value=Record(id=identity,tenant_id=tenant,sku_id=None,kind=config.CLAIM_KIND,request_key=identity,
        request_hash=config.digest({'until':str(until),'target_key':target_key}),fingerprint=config.digest(snapshot),snapshot=snapshot,created_by='system:telegram-report')
    db.add(value);db.flush()
    return value


def seal_window(db,tenant,row,until,targets):
    """Changing a configuration cannot add recipients to an already started window."""
    identity=claim_id(tenant,until,'@window')
    prior=db.scalar(select(Record).where(Record.tenant_id==tenant,Record.kind==config.CLAIM_KIND,Record.id==identity))
    if prior:
        if config.digest(prior.snapshot)!=prior.fingerprint:raise HTTPException(409,'Нарушена целостность окна рассылки')
        return prior.snapshot['configuration_id']==row.id
    snapshot={'entry_kind':'window','configuration_id':row.id,'configuration_version':row.snapshot['version'],
        'until':str(until),'targets':targets,'claimed_at':now().isoformat()}
    db.add(Record(id=identity,tenant_id=tenant,sku_id=None,kind=config.CLAIM_KIND,request_key=identity,
        request_hash=config.digest({'until':str(until),'entry_kind':'window'}),fingerprint=config.digest(snapshot),snapshot=snapshot,created_by='system:telegram-report'))
    db.flush()
    return True


def result(db,tenant,delivery,status,error_code=None):
    identity=str(uuid5(NAMESPACE_URL,'telegram-report-result:'+delivery.id))
    snapshot={'delivery_id':delivery.id,'target_key':delivery.snapshot['target_key'],'until':delivery.snapshot['until'],
        'configuration_version':delivery.snapshot['configuration_version'],'status':status,'error_code':error_code,'finished_at':now().isoformat()}
    db.add(Record(id=identity,tenant_id=tenant,sku_id=None,kind=config.RESULT_KIND,request_key=identity,
        request_hash=config.digest({'delivery_id':delivery.id}),fingerprint=config.digest(snapshot),snapshot=snapshot,created_by='system:telegram-report'))
    if status=='sent':
        db.add(Audit(tenant_id=tenant,actor='system:telegram-report',action=ACTION,detail={'week':delivery.snapshot['until'],
            'target_key':delivery.snapshot['target_key'],'delivery_id':delivery.id,'method':'sendMessage','complete':delivery.snapshot['complete'],
            'configuration_version':delivery.snapshot['configuration_version'],'ai_comment':delivery.snapshot.get('ai_comment',False)}))


def run_configured(engine,tenant,*,at=None,until_override=None,manual=False):
    at=at or now()
    if at.tzinfo is None:at=at.replace(tzinfo=timezone.utc)
    response={'sent':0,'failed':0,'unknown':0,'skipped':0,'configured':False}
    with Session(engine) as db:
        row=config.latest(db,tenant)
        if row is None:return response
        response['configured']=True
        settings=config.options(row)
        if not settings.enabled:
            return {**response,'status':'disabled'}
        if not manual and at<datetime.fromisoformat(row.snapshot['starts_at']):
            return {**response,'status':'not_due'}
        if not manual and config.current_occurrence(settings,at) is None:
            return {**response,'status':'not_due'}
        anchor=until_override or config.until_for(settings,at)
        window=tg.report_window(anchor,period=settings.period,comparison_mode=settings.comparison_mode)
        until=window.until
        targets=list(settings.targets)
        version=row.snapshot['version']
    for target_key in targets:
        with Session(engine) as db:
            config.lock_tenant(db,tenant)
            current=config.latest(db,tenant)
            if current is None or current.snapshot['version']!=version or not config.options(current).enabled:
                db.rollback();return {**response,'status':'configuration_changed'}
            if not config.connection(tenant)['ready']:
                db.rollback();return {**response,'status':'bot_not_connected'}
            actor=config.owner_actor(db,current)
            prior=db.scalar(select(Record.id).where(Record.tenant_id==tenant,Record.kind==config.CLAIM_KIND,
                Record.id==claim_id(tenant,until,target_key)))
            if prior:
                response['skipped']+=1;db.rollback();continue
            report=tg.report(db,tenant,anchor,settings=settings,user=actor)
            if not report['complete'] and not settings.send_incomplete:
                db.rollback();return {**response,'status':'waiting_for_sales'}
            if settings.frequency == 'weekly' or settings.period in ('last_7_days', 'previous_week'):
                from .telegram_ai import comment
                # Model work uses its own short transactions. Release the SQLite
                # writer lease / configuration lock, then recheck before claiming.
                db.commit()
                value = comment(engine, actor, report)
                config.lock_tenant(db, tenant)
                current = config.latest(db, tenant)
                if current is None or current.snapshot['version'] != version or not config.options(current).enabled:
                    db.rollback();return {**response, 'status': 'configuration_changed'}
                config.owner_actor(db, current)
                if value: report['comment'] = value
            if not seal_window(db,tenant,current,until,targets):
                db.rollback();return {**response,'status':'window_already_claimed'}
            delivery=claim(db,tenant,current,target_key,until,report)
            if delivery is None:
                response['skipped']+=1;db.rollback();continue
            db.commit()
            # Resolve the owner and recipient again after the durable claim.
            current=config.latest(db,tenant)
            if current is None or current.id!=row.id or not config.options(current).enabled:
                result(db,tenant,delivery,'cancelled','CONFIGURATION_CHANGED');db.commit();response['skipped']+=1;continue
            try:
                config.owner_actor(db,current)
                target=config.destinations(tenant).get(target_key)
                if target is None:raise HTTPException(409,'Destination removed')
                token=config.secret_values().get('TELEGRAM_BOT_TOKEN','')
                if not config.connection(tenant)['ready']:raise HTTPException(409,'Bot disabled')
            except HTTPException:
                result(db,tenant,delivery,'cancelled','CURRENT_AUTHORITY_UNAVAILABLE');db.commit();response['skipped']+=1;continue
            status,error='sent',None
            try:
                tg.send(token,target,report,base=os.environ.get('TELEGRAM_API_URL') or tg.API)
            except tg.TelegramError as failure:
                status,error='failed','TELEGRAM_REJECTED_'+str(failure.status)
            except Exception:
                # A transport failure might happen after Telegram accepted the
                # message. The committed claim is intentionally retained.
                status,error='unknown','DELIVERY_UNKNOWN'
            result(db,tenant,delivery,status,error);db.commit()
            response[status if status!='sent' else 'sent']+=1
    return {**response,'status':'complete'}


def system_alert(tenant, text):
    """Opt-in (SYSTEM_HEALTH_TELEGRAM=true) copy of a platform health alert to the report chats."""
    if os.getenv('SYSTEM_HEALTH_TELEGRAM', '').strip().lower() != 'true':
        return 0
    token = config.secret_values().get('TELEGRAM_BOT_TOKEN', '')
    sent = 0
    for target in (config.destinations(tenant).values() if token else ()):
        try:
            tg.call(token, 'sendMessage', {**tg.destination(target), 'text': text[:4000], 'link_preview_options': {'is_disabled': True}})
            sent += 1
        except (tg.TelegramError, OSError) as error:
            # Status only: the token is part of the request URL.
            LOGGER.warning('System health Telegram alert failed: %s', getattr(error, 'status', type(error).__name__))
    return sent


def tick(engine):
    tenant=config.bot_tenant()
    if tenant is None:return {'sent':0,'failed':0,'unknown':0,'status':'tenant_not_bound'}
    try:return run_configured(engine,tenant)
    except HTTPException:
        return {'sent':0,'failed':1,'unknown':0,'status':'current_authority_blocked'}
