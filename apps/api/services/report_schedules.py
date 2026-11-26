"""Delegated MSK schedules and durable at-most-once Telegram delivery claims."""
import html
import os
from datetime import timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import now
from ..report_models import SavedReport, ReportSchedule, ReportDelivery
from ..report_schemas import Query
from ..security import permissions
from . import reports_v3 as reports, telegram_report_settings as config, telegram_report as transport
from .audit import log


def options(settings):
    return SimpleNamespace(timezone='Europe/Moscow',frequency=settings['frequency'],weekday=settings['weekday'],
                           run_time=settings['run_time'])


def authority(user):
    return {'owner_subject':user['id'],'owner_roles':list(user['roles']),'owner_permissions':sorted(permissions(user))}


def owner(db,schedule):
    user=config.owner_actor(db,SimpleNamespace(tenant_id=schedule.tenant_id,snapshot=schedule.authority))
    reports.authorize(user)
    return user


def get(db,user,identity):
    obj=reports.document(db,user,SavedReport,identity)
    schedule=db.scalar(select(ReportSchedule).where(ReportSchedule.tenant_id==user['tenant_id'],ReportSchedule.report_id==obj.id))
    return {'version':obj.version,'settings':schedule.settings if schedule else {},
        'next_run_at':config.next_run(options(schedule.settings)) if schedule and schedule.enabled else None}


def save(db,user,identity,body):
    config.authorize(user); config.lock_tenant(db,user['tenant_id'])
    obj=reports.document(db,user,SavedReport,identity,True)
    if obj.version!=body.version: raise HTTPException(409,'Отчёт изменился')
    settings=body.model_dump(exclude={'version'}); settings['targets']=list(dict.fromkeys(body.targets))
    if body.enabled:
        if not body.targets or any(k not in config.destinations(user['tenant_id']) for k in body.targets): raise HTTPException(422,'Выберите подключённые чаты Telegram')
        if not config.connection(user['tenant_id'])['ready']: raise HTTPException(409,'Бот не подключён к организации')
    schedule=db.scalar(select(ReportSchedule).where(ReportSchedule.tenant_id==user['tenant_id'],ReportSchedule.report_id==identity).with_for_update())
    starts=config.next_run(options(settings))
    from datetime import datetime
    if schedule is None:
        schedule=ReportSchedule(tenant_id=user['tenant_id'],report_id=identity,settings=settings,authority=authority(user),
            enabled=body.enabled,starts_at=datetime.fromisoformat(starts)); db.add(schedule)
    else:
        schedule.settings=settings; schedule.authority=authority(user); schedule.enabled=body.enabled
        schedule.version+=1; schedule.starts_at=datetime.fromisoformat(starts)
    if body.enabled: reports.document(db,owner(db,schedule),SavedReport,identity)
    obj.version+=1
    log(db,user,'reports.schedule_saved',{'report_id':identity,'version':obj.version,'enabled':body.enabled,'target_count':len(body.targets)})
    db.flush()
    return {'version':obj.version,'settings':settings,'next_run_at':starts if body.enabled else None}


def window(body,schedule,at):
    until=at.astimezone(ZoneInfo('Europe/Moscow')).date()-timedelta(days=1)
    mode=schedule.settings['period']
    if mode=='fixed': return body
    if mode=='previous_month':
        until=until.replace(day=1)-timedelta(days=1) if until.month==at.astimezone(ZoneInfo('Europe/Moscow')).month else until
        since=until.replace(day=1)
    else: since=until-timedelta(days=6 if mode=='last_7_days' else 0)
    return body.model_copy(update={'period':type(body.period)(since=since,until=until)})


def message(obj,result):
    names={k:n for k,n,*_ in reports.SPECS}
    units={k:u for k,n,u,*_ in reports.SPECS}
    from datetime import date
    lines=[html.escape(obj.name),date.fromisoformat(result['period']['since']).strftime('%d.%m.%Y')+' — '+date.fromisoformat(result['period']['until']).strftime('%d.%m.%Y')]
    def number(c):
        if c['value'] is None:
            if c['known_value'] is not None: return html.escape(c['known_value'])+' (неполно)'
            return 'нет данных'
        from decimal import Decimal
        return format(Decimal(c['value']).quantize(Decimal('.01')),',').replace(',',' ')
    for key,c in result['totals']['metrics'].items(): lines.append(html.escape(names.get(key,key))+': '+number(c)+' '+units.get(key,''))
    sku_names = result.get('sku_names', {})
    for row in result['rows'][:10]:
        dims = ' / '.join((sku_names.get(str(value)) if key in ('sku', 'sku_id') else None)
                          or (str(value)[:100] if value is not None else 'нет данных')
                          for key, value in row['dimensions'].items())
        values='; '.join(number(v) for v in row['metrics'].values())
        lines.append(html.escape(dims)+': '+values)
    if result['truncated'] or result['row_count']>10: lines.append('Показана часть строк; итоги по всему запросу.')
    bounded=[]; size=0
    for line in lines:
        if size+len(line)>3600:
            bounded.append('Таблица сокращена.'); break
        bounded.append(line); size+=len(line)+1
    bounded.append(f'<a href="https://platform.slimteam.ru/reports/{html.escape(obj.id,quote=True)}">Открыть отчёт</a>')
    # No graph: the backend-only package has no chart renderer dependency.
    return '\n'.join(bounded)


def send(token,target,text):
    transport.call(token,'sendMessage',{**transport.destination(target),'text':text,'parse_mode':'HTML','disable_web_page_preview':True})


def tick(engine,*,at=None):
    if os.getenv('PLATFORM_REPORT_SCHEDULES_ENABLED','false').lower()!='true': return {'status':'disabled','sent':0}
    at=at or now()
    if at.tzinfo is None: at=at.replace(tzinfo=timezone.utc)
    counts={'sent':0,'unknown':0,'blocked':0,'skipped':0}
    with Session(engine) as db:
        ids=list(db.execute(select(ReportSchedule.tenant_id,ReportSchedule.id).where(ReportSchedule.enabled.is_(True))))
    for tenant,identity in ids:
        try:
            with Session(engine) as db:
                config.lock_tenant(db,tenant)
                schedule=db.scalar(select(ReportSchedule).where(ReportSchedule.tenant_id==tenant,ReportSchedule.id==identity).with_for_update())
                starts=schedule.starts_at
                if starts.tzinfo is None: starts=starts.replace(tzinfo=timezone.utc)
                occurrence=config.current_occurrence(options(schedule.settings),at)
                if not schedule.enabled or starts>at or not occurrence: continue
                user=owner(db,schedule); obj=reports.document(db,user,SavedReport,schedule.report_id)
                result=reports.execute(db,user,window(Query.model_validate(obj.query),schedule,at))
                text=message(obj,result)
                targets=list(schedule.settings['targets']); day=occurrence.date(); version=schedule.version
            for target_key in targets:
                with Session(engine) as db:
                    config.lock_tenant(db,tenant)
                    schedule=db.scalar(select(ReportSchedule).where(ReportSchedule.tenant_id==tenant,ReportSchedule.id==identity).with_for_update())
                    if not schedule.enabled or schedule.version!=version: break
                    user=owner(db,schedule); obj=reports.document(db,user,SavedReport,schedule.report_id)
                    prior=db.scalar(select(ReportDelivery).where(ReportDelivery.tenant_id==tenant,ReportDelivery.report_id==obj.id,
                        ReportDelivery.occurrence==day,ReportDelivery.target==target_key))
                    if prior: counts['skipped']+=1; continue
                    if not config.connection(tenant)['ready'] or target_key not in config.destinations(tenant): raise HTTPException(403,'Адресат недоступен')
                    # Rebuild after acquiring the claim lock, using current access.
                    query_body=window(Query.model_validate(obj.query),schedule,at)
                    result=reports.execute(db,user,query_body); text=message(obj,result)
                    report_version=obj.version
                    delivery=ReportDelivery(tenant_id=tenant,report_id=obj.id,occurrence=day,target=target_key,status='claimed')
                    db.add(delivery); db.flush()
                    log(db,user,'reports.delivery_claimed',{'report_id':obj.id,'delivery_id':delivery.id,'target_key':target_key})
                    db.commit()
                    # A timeout/crash retains the claim and never blindly retries.
                    try:
                        db.refresh(schedule)
                        if not schedule.enabled or schedule.version!=version: raise HTTPException(403,'Расписание изменилось')
                        current_user=owner(db,schedule)
                        current_report=reports.document(db,current_user,SavedReport,schedule.report_id)
                        if current_report.version!=report_version: raise HTTPException(403,'Отчёт изменился')
                        # Reauthorize the exact source that produced the message,
                        # including a payroll grant or table ACL revoked after claim.
                        result=reports.execute(db,current_user,query_body); text=message(current_report,result)
                        target=config.destinations(tenant).get(target_key)
                        if target is None or not config.connection(tenant)['ready']: raise HTTPException(403,'Адресат отключён')
                        send(config.secret_values().get('TELEGRAM_BOT_TOKEN',''),target,text)
                        delivery.status='sent'; counts['sent']+=1
                    except HTTPException:
                        delivery.status='blocked'; delivery.error='AUTHORITY_CHANGED'; counts['blocked']+=1
                    except Exception:
                        delivery.status='unknown'; delivery.error='DELIVERY_UNKNOWN'; counts['unknown']+=1
                    log(db,{'id':'system:reports-v3','tenant_id':tenant},'reports.delivery_finished',
                        {'delivery_id':delivery.id,'status':delivery.status,'error':delivery.error})
                    db.commit()
        except HTTPException:
            counts['blocked']+=1
    return {'status':'complete',**counts}
