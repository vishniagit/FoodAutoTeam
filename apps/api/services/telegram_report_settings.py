"""Tenant-owned Telegram report preferences; secrets stay in server environment.

Configuration revisions use the existing immutable calculation registry. A
saved automation is delegated by a real active employee and checked afresh
against their current roles and access policy before preview or delivery.
"""
from ..security import effective_roles
from calendar import monthrange
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import json
import os
import re
from typing import Literal
from uuid import UUID, NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import BigInteger, bindparam, func, select

from ..calculation_models import CalculationRecord as Record
from ..models import now
from ..security import enabled_actor, permissions
from ..workspace_models import Employee
from .access_policy_runtime import resolve
from .access_scope_guard import bind_effective_actor
from .audit import log
from .catalog_code_reservation import writer_lease

KIND = 'telegram_report_config'
CLAIM_KIND = 'telegram_report_delivery'
RESULT_KIND = 'telegram_report_result'
ROOT = Path(__file__).resolve().parents[3]
TARGET = re.compile(r'-?[1-9]\d{0,18}(?::[1-9]\d{0,9})?')
ReportPeriod=Literal['month_to_date','last_7_days','previous_day','previous_week','previous_month']
ComparisonMode=Literal['auto','previous_period','previous_week','previous_month','previous_year']
ReportFrequency=Literal['daily','weekly','monthly']


class ReportOptions(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    enabled:bool=Field(False,strict=True)
    targets:list[str]=Field(default_factory=list,max_length=10)
    providers:list[Literal['wb','ozon','ym']]=Field(default_factory=lambda:['wb','ozon','ym'],min_length=1,max_length=3)
    sections:list[Literal['total','channels','leaders','volume','returns']]=Field(default_factory=lambda:['total','channels','leaders'],min_length=1,max_length=5)
    top_count:int=Field(5,ge=1,le=10,strict=True)
    comparison:bool=Field(True,strict=True)
    show_codes:bool=Field(False,strict=True)
    send_incomplete:bool=Field(True,strict=True)
    title:str=Field('Продажи',min_length=1,max_length=80)
    period:ReportPeriod='month_to_date'
    comparison_mode:ComparisonMode='auto'
    frequency:ReportFrequency='weekly'
    weekday:int=Field(0,ge=0,le=6,strict=True)
    monthday:int=Field(1,ge=1,le=31,strict=True)
    run_time:str=Field('07:00',pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    timezone:str=Field('Europe/Moscow',min_length=1,max_length=64)

    @field_validator('timezone')
    @classmethod
    def zone(cls,value):
        try: ZoneInfo(value)
        except (ZoneInfoNotFoundError,ValueError): raise ValueError('Выберите действующий часовой пояс') from None
        return value

    @field_validator('title')
    @classmethod
    def title_text(cls,value):
        if any(ord(c)<32 or ord(c)==127 for c in value):raise ValueError('Заголовок должен быть одной строкой')
        return value

    @model_validator(mode='after')
    def unique_values(self):
        for values in (self.targets,self.providers,self.sections):
            if len(values)!=len(set(values)):raise ValueError('Повторяющиеся значения не допускаются')
        if any(not re.fullmatch(r'[a-f0-9]{64}',value) for value in self.targets):raise ValueError('Выберите подключённый серверный адресат')
        return self


class SaveSettings(ReportOptions):
    version:int=Field(ge=0,strict=True)
    request_key:UUID


class PresetSettings(BaseModel):
    """A draft patch cannot activate delivery or replace existing recipients."""
    model_config=ConfigDict(extra='forbid')
    title:str
    period:ReportPeriod
    comparison_mode:ComparisonMode
    frequency:ReportFrequency
    weekday:int=0
    monthday:int=1
    comparison:bool=True


class ReportPreset(BaseModel):
    id:str
    title:str
    description:str
    popular:bool=False
    settings:PresetSettings


class PresetCatalog(BaseModel):
    items:list[ReportPreset]


def preset_catalog():
    specs=[
        ('legacy_month_to_date','Как сейчас','С начала месяца по последний завершённый день против тех же дат прошлого месяца.',
            'month_to_date','auto','weekly',False),
        ('weekly_comparison','Неделя к неделе','Последняя закрытая неделя с понедельника по воскресенье против предыдущей полной недели.',
            'previous_week','previous_period','weekly',True),
        ('rolling_7_days','Последние 7 дней','Семь завершённых дней против предшествующих семи дней; отправка каждый день.',
            'last_7_days','previous_period','daily',False),
        ('daily_comparison','Вчера к позавчера','Последний завершённый день против предшествующего дня.',
            'previous_day','previous_period','daily',False),
        ('daily_week_comparison','Вчера к тому же дню недели','Последний завершённый день против того же дня недели неделю назад.',
            'previous_day','previous_week','daily',True),
        ('monthly_comparison','Месяц к месяцу','Полный прошедший календарный месяц против предыдущего; отправка первого числа.',
            'previous_month','previous_period','monthly',True),
        ('yearly_comparison','С начала месяца к прошлому году','С начала месяца по последний завершённый день против тех же дат прошлого года.',
            'month_to_date','previous_year','weekly',False),
    ]
    return PresetCatalog(items=[ReportPreset(id=identity,title=title,description=description,popular=popular,
        settings=PresetSettings(title='Продажи',period=period,comparison_mode=mode,frequency=frequency))
        for identity,title,description,period,mode,frequency,popular in specs])


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()


def secret_values():
    """Read only two fixed credential keys; no shell interpolation or logging."""
    values={}
    path=ROOT/'.env.telegram'
    if path.is_file():
        for line in path.read_text(encoding='utf-8').splitlines():
            key,separator,value=line.strip().partition('=')
            if separator and key in {'TELEGRAM_BOT_TOKEN','TELEGRAM_REPORT_CHAT_IDS'}:
                values[key]=value.strip().strip('"').strip("'")
    for key in ('TELEGRAM_BOT_TOKEN','TELEGRAM_REPORT_CHAT_IDS'):
        if key in os.environ:values[key]=os.environ[key].strip()
    return values


def bot_tenant():
    return os.getenv('MARKETPLACE_TENANT_ID') or ('demo' if os.getenv('DEMO_MODE','').lower()=='true' else None)


def destinations(tenant):
    if bot_tenant()!=tenant:return {}
    targets=[value.strip() for value in secret_values().get('TELEGRAM_REPORT_CHAT_IDS','').split(',') if value.strip()]
    return {sha256((tenant+'|'+target).encode()).hexdigest():target for target in dict.fromkeys(targets) if TARGET.fullmatch(target)}


def destination_label(target):
    chat,_,topic=target.partition(':')
    return ('Группа' if chat.startswith('-') else 'Личный чат')+' …'+chat[-4:]+(' · тема …'+topic[-3:] if topic else '')


def connection(tenant):
    values=secret_values()
    bound=bot_tenant()==tenant
    token=values.get('TELEGRAM_BOT_TOKEN','')
    configured=bool(re.fullmatch(r'\d+:[\w-]{20,}',token))
    return {'token_configured':configured if bound else False,'tenant_bound':bound,'ready':bound and configured,
        'destinations':[{'key':key,'label':destination_label(value)} for key,value in destinations(tenant).items()],
        'secret_source':'server_environment','setup_hint':'Токен и ID чатов хранятся на сервере в .env.telegram. Добавьте бота в чат и внесите адрес в TELEGRAM_REPORT_CHAT_IDS; здесь выбираются подключённые адресаты без раскрытия ID.'}


def authorize(user):
    if not effective_roles(user)&{'head','admin'} or not {'team.write','marketplace_reports.read'}<=permissions(user):
        raise HTTPException(403,'Настройки рассылки доступны руководителю и администратору с доступом к отчётам')
    from .calculation_center import whole_workspace
    whole_workspace(user)


def latest(db,tenant):
    row=db.scalar(select(Record).where(Record.tenant_id==tenant,Record.kind==KIND)
        .order_by(Record.snapshot['version'].as_integer().desc()).limit(1))
    if row and digest(row.snapshot)!=row.fingerprint:raise HTTPException(409,'Целостность настроек рассылки нарушена')
    return row


def options(row):
    return ReportOptions.model_validate(row.snapshot['settings']) if row else ReportOptions()


def owner_actor(db,row):
    tenant=row.tenant_id;source=row.snapshot
    subject=source['owner_subject']
    employee=db.scalar(select(Employee).where(Employee.tenant_id==tenant,Employee.subject==subject))
    base=enabled_actor(db,{'id':subject,'tenant_id':tenant,'roles':source['owner_roles'],'demo':False})
    # A personal local account is an authoritative, revocable identity even
    # before its optional team card exists. External identities need that card.
    if employee is None and not subject.startswith('local:'):
        raise HTTPException(403,'Владелец рассылки не связан с активным сотрудником')
    roles=set(source['owner_roles'])&set(base['roles'])
    if employee is not None:roles&=set(employee.roles)
    roles=sorted(roles)
    if not roles:raise HTTPException(403,'Роль владельца изменилась; сохраните настройки заново')
    actor={'id':subject,'tenant_id':tenant,'roles':roles,'demo':False}
    context=resolve(db,actor)
    if context.blocked or context.brands.mode!='all' or context.categories.mode!='all':
        raise HTTPException(403,'Текущая область доступа владельца не разрешает общую рассылку')
    actor=bind_effective_actor(actor,context)
    if 'marketplace_reports.read' not in permissions(actor) or 'marketplace_reports.read' not in source['owner_permissions']:
        raise HTTPException(403,'У владельца больше нет доступа к отчётам продаж')
    return actor


def current_occurrence(settings,at=None):
    """At most the current local schedule day; no historical catch-up loop."""
    at=at or now()
    if at.tzinfo is None:at=at.replace(tzinfo=timezone.utc)
    local=at.astimezone(ZoneInfo(settings.timezone))
    scheduled=local_slot(settings,local)
    if not scheduled_day(settings,local):return None
    if at.astimezone(timezone.utc)<scheduled.astimezone(timezone.utc):return None
    return scheduled


def scheduled_day(settings,local):
    if settings.frequency=='weekly':return local.weekday()==settings.weekday
    if settings.frequency=='monthly':return local.day==min(settings.monthday,monthrange(local.year,local.month)[1])
    return True


def local_slot(settings,local):
    hour,minute=map(int,settings.run_time.split(':'))
    candidate=local.replace(hour=hour,minute=minute,second=0,microsecond=0,fold=0)
    # Resolve a nonexistent DST wall time forward; a repeated wall time uses
    # its first occurrence, with the durable day key preventing a second send.
    return candidate.astimezone(timezone.utc).astimezone(ZoneInfo(settings.timezone))


def next_run(settings,at=None):
    at=at or now()
    if at.tzinfo is None:at=at.replace(tzinfo=timezone.utc)
    local=at.astimezone(ZoneInfo(settings.timezone))
    for offset in range(63):
        day=local+timedelta(days=offset)
        if not scheduled_day(settings,day):continue
        candidate=local_slot(settings,day)
        if candidate.astimezone(timezone.utc)>at.astimezone(timezone.utc):return candidate.astimezone(timezone.utc).isoformat()
    raise ValueError('Не удалось определить следующий слот расписания')


def until_for(settings,at=None):
    at=at or now()
    if at.tzinfo is None:at=at.replace(tzinfo=timezone.utc)
    day=at.astimezone(ZoneInfo(settings.timezone)).date()
    return day-timedelta(days=1)


def present(db,user,row=None):
    authorize(user)
    row=latest(db,user['tenant_id']) if row is None else row
    settings=options(row)
    owner_ready=False;owner_problem=None
    if row:
        try:owner_actor(db,row);owner_ready=True
        except HTTPException as error:owner_problem=error.detail
    return {'version':row.snapshot['version'] if row else 0,'settings':settings.model_dump(),
        'connection':connection(user['tenant_id']),'owner_ready':owner_ready,'owner_problem':owner_problem,
        'next_run_at':next_run(settings) if settings.enabled else None,'persisted':row is not None,
        'legacy_active':row is None and connection(user['tenant_id'])['ready'] and bool(destinations(user['tenant_id'])),
        'scheduler':'existing_worker','external_messages_sent':0}


def lock_tenant(db,tenant):
    writer_lease(db)
    if db.get_bind().dialect.name=='postgresql':
        key=int.from_bytes(sha256(('telegram-report-config:'+tenant).encode()).digest()[:8],'big',signed=True)
        db.execute(select(func.pg_advisory_xact_lock(bindparam('telegram_config_lock',key,type_=BigInteger))))


def save(db,user,body):
    authorize(user);lock_tenant(db,user['tenant_id'])
    payload=body.model_dump(mode='json');request_hash=digest({'actor':user['id'],'body':payload})
    prior=db.scalar(select(Record).where(Record.tenant_id==user['tenant_id'],Record.request_key==str(body.request_key)))
    if prior:
        if prior.kind!=KIND or prior.request_hash!=request_hash:raise HTTPException(409,'Ключ уже использован с другими настройками')
        return {**present(db,user,prior),'unchanged':True}
    old=latest(db,user['tenant_id']);version=old.snapshot['version'] if old else 0
    if version!=body.version:raise HTTPException(409,'Настройки изменились; обновите страницу, сохранив свой черновик')
    settings=ReportOptions.model_validate(body.model_dump(exclude={'version','request_key'}))
    if settings.enabled and not settings.targets:raise HTTPException(422,'Для включённой рассылки укажите хотя бы один адресат')
    if settings.enabled and any(key not in destinations(user['tenant_id']) for key in settings.targets):
        raise HTTPException(409,'Адресаты изменились на сервере; выберите их заново')
    snapshot={'version':version+1,'settings':settings.model_dump(),'owner_subject':user['id'],'starts_at':next_run(settings),
        'owner_roles':sorted(user['roles']),'owner_permissions':sorted(permissions(user)), 'previous_hash':old.fingerprint if old else None}
    row=Record(id=str(uuid5(NAMESPACE_URL,'telegram-report-config:'+user['tenant_id']+':'+str(version+1))),tenant_id=user['tenant_id'],
        sku_id=None,kind=KIND,request_key=str(body.request_key),request_hash=request_hash,fingerprint=digest(snapshot),snapshot=snapshot,created_by=user['id'])
    if settings.enabled:
        if not connection(user['tenant_id'])['ready']:raise HTTPException(409,'Сначала подключите серверный токен бота к этой организации')
        owner_actor(db,row)
    db.add(row);db.flush()
    log(db,user,'telegram.report_configured',{'version':version+1,'enabled':settings.enabled,'target_count':len(settings.targets),
        'providers':settings.providers,'sections':settings.sections,'frequency':settings.frequency,'timezone':settings.timezone})
    return {**present(db,user,row),'unchanged':False}
