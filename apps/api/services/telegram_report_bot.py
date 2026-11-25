"""Private, delegated report controls. No webhook or automatic enablement.

Only the opt-in poller consumes Telegram updates. Every input and draft is
committed with an immutable identity before a reply; only an explicit final
confirmation calls the shared report-settings writer. Telegram failures never
cause a blind replay of a save or a confidential reply.
"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import escape, unescape
import json
import os
import re
import secrets
import socket
import urllib.error
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import BigInteger, String, cast, func, select
from sqlalchemy.orm import Session

from ..calculation_models import CalculationRecord as Record
from ..models import now
from ..security import enabled_actor, permissions
from ..workspace_models import Employee
from . import telegram_report as tg, telegram_report_settings as config
from .access_policy_runtime import resolve
from .access_scope_guard import bind_effective_actor
from .audit import log

LINK='telegram_bot_link'
BINDING='telegram_bot_binding'
DRAFT='telegram_bot_draft'
UPDATE='telegram_bot_update'
POLL='telegram_bot_poll'
OFFSET='telegram_bot_offset'
KINDS=(LINK,BINDING,DRAFT,UPDATE,POLL,OFFSET)
MAX_BYTES=65536
LINK_SECONDS=600
DRAFT_SECONDS=1800
BINDING_DAYS=30
LEASE_SECONDS=180
MAX_UPDATES=5
# A single lost poll is picked up by the next cycle (~40 s) without losing input:
# only a network failure that lasts this long is reported as a failed stage.
NETWORK_GRACE_SECONDS=300
SECTIONS={'total':'Общая выручка','channels':'Выручка по площадкам','leaders':'Лидеры продаж','volume':'Количество продаж','returns':'Возвраты'}
PROVIDERS={'wb':'WB','ozon':'Ozon','ym':'Яндекс Маркет'}
PERIODS={'previous_day':'Вчера','last_7_days':'Последние 7 дней','previous_week':'Предыдущая неделя','month_to_date':'Текущий месяц','previous_month':'Предыдущий месяц'}
COMPARISONS={'auto':'По сценарию','previous_period':'Предыдущий период','previous_week':'Те же дни неделю назад','previous_month':'Месяц к месяцу','previous_year':'Год к году'}
FREQUENCIES={'daily':'Каждый день','weekly':'Раз в неделю','monthly':'Раз в месяц'}
WEEKDAYS=('Пн','Вт','Ср','Чт','Пт','Сб','Вс')


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def menu_enabled():
    """One fixed, literal flag; environment explicitly overrides the file."""
    value=os.environ.get('TELEGRAM_REPORT_MENU_ENABLED')
    if value is None:
        path=config.ROOT/'.env.telegram'
        if path.is_file():
            for line in path.read_text(encoding='utf-8').splitlines():
                key,separator,raw=line.strip().partition('=')
                if separator and key=='TELEGRAM_REPORT_MENU_ENABLED':value=raw.strip().strip('"').strip("'")
    return str(value).lower()=='true'


def bot_id():
    token=config.secret_values().get('TELEGRAM_BOT_TOKEN','')
    if not re.fullmatch(r'\d+:[\w-]{20,}',token):raise HTTPException(409,'Серверный бот ещё не подключён')
    return token.partition(':')[0]


def identity(kind,*parts):
    return str(uuid5(NAMESPACE_URL,kind+':'+':'.join(map(str,parts))))


def checked(row):
    if row is None:return None
    try:valid=len(json.dumps(row.snapshot,ensure_ascii=False).encode())<=MAX_BYTES and config.digest(row.snapshot)==row.fingerprint
    except (TypeError,ValueError):valid=False
    if not valid:raise HTTPException(409,'Целостность состояния меню не подтверждена')
    return row


def latest(db,tenant,kind,*conditions):
    # Read the size before materializing private JSON; never fall back past a
    # corrupt newest record to older, possibly revoked authority.
    item=db.execute(select(Record.id,func.length(cast(Record.snapshot,String))).where(
        Record.tenant_id==tenant,Record.kind==kind,Record.snapshot['bot'].as_string()==bot_id(),*conditions)
        .order_by(Record.snapshot['sequence'].as_integer().desc(),Record.created_at.desc(),Record.id.desc()).limit(1)).first()
    if item is None:return None
    if item[1] is None or item[1]>MAX_BYTES:raise HTTPException(409,'Состояние меню превышает допустимый размер')
    return checked(db.get(Record,item[0]))


def write(db,tenant,kind,snapshot,*,key=None,actor='system:telegram-menu'):
    if kind not in KINDS:raise ValueError('Unregistered bot evidence kind')
    previous=latest(db,tenant,kind)
    value={**snapshot,'bot':bot_id(),'sequence':(previous.snapshot['sequence']+1 if previous else 1)}
    if len(json.dumps(value,ensure_ascii=False).encode())>MAX_BYTES:raise HTTPException(422,'Состояние меню превышает допустимый размер')
    key=key or str(uuid4())
    row=Record(id=key,tenant_id=tenant,sku_id=None,kind=kind,request_key=key,request_hash=config.digest(value),
        fingerprint=config.digest(value),snapshot=value,created_by=actor)
    db.add(row);db.flush();return row


def employee_actor(db,tenant,subject,roles):
    employee=db.scalar(select(Employee).where(Employee.tenant_id==tenant,Employee.subject==subject))
    base=enabled_actor(db,{'id':subject,'tenant_id':tenant,'roles':list(roles),'demo':False})
    if employee is None and not subject.startswith('local:'):
        raise HTTPException(403,'Нужен активный личный профиль сотрудника')
    current=set(base['roles'])&set(roles)
    if employee is not None:current&=set(employee.roles)
    current=sorted(current)
    if not current:raise HTTPException(403,'Текущие роли больше не разрешают управление отчётом')
    actor={'id':subject,'tenant_id':tenant,'roles':current,'demo':False}
    actor=bind_effective_actor(actor,resolve(db,actor));config.authorize(actor)
    return actor


def portal_actor(db,user):
    config.authorize(user)
    if user.get('demo') or user['id'].startswith('demo:'):raise HTTPException(403,'Для привязки нужен личный вход руководителя или администратора')
    return employee_actor(db,user['tenant_id'],user['id'],user['roles'])


def subject_binding(db,tenant,subject):
    return latest(db,tenant,BINDING,Record.snapshot['subject'].as_string()==subject)


def binding_active(row):
    return bool(row and row.snapshot['active'] and aware(datetime.fromisoformat(row.snapshot['expires_at']))>aware(now()))


def bound_actor(db,tenant,sender):
    row=latest(db,tenant,BINDING,cast(Record.snapshot['sender'].as_string(),BigInteger)==sender)
    if not binding_active(row):raise HTTPException(403,'Сначала свяжите личный Telegram с порталом')
    current=subject_binding(db,tenant,row.snapshot['subject'])
    if current is None or current.id!=row.id:raise HTTPException(403,'Привязка отозвана или заменена')
    actor=employee_actor(db,tenant,row.snapshot['subject'],row.snapshot['roles'])
    return actor,row


def status(db,user):
    actor=portal_actor(db,user)
    ready=config.connection(user['tenant_id'])['ready']
    row=subject_binding(db,user['tenant_id'],actor['id']) if ready else None
    linked=binding_active(row)
    return {'enabled':menu_enabled(),'linked':linked,
        'link_ready':menu_enabled() and ready,
        'linked_label':'Личный чат …'+str(row.snapshot['sender'])[-4:] if linked else None,
        'expires_at':row.snapshot['expires_at'] if linked else None}


def issue_link(db,user):
    actor=portal_actor(db,user);tenant=user['tenant_id']
    if not menu_enabled() or not config.connection(tenant)['ready']:raise HTTPException(409,'Приём команд Telegram ещё не включён на сервере')
    config.lock_tenant(db,tenant)
    code=secrets.token_urlsafe(24);expires=aware(now())+timedelta(seconds=LINK_SECONDS)
    row=write(db,tenant,LINK,{'subject':actor['id'],'roles':actor['roles'],'permissions':sorted(permissions(actor)),
        'token_hash':sha256(code.encode()).hexdigest(),'expires_at':expires.isoformat(),'issued_at':aware(now()).isoformat()},actor=actor['id'])
    log(db,actor,'telegram.bot_link_issued',{'id':row.id,'expires_at':expires.isoformat()})
    return {'code':code,'command':'/link '+code,'expires_at':expires.isoformat(),'expires_in':LINK_SECONDS}


def revoke(db,user):
    actor=portal_actor(db,user);tenant=user['tenant_id'];config.lock_tenant(db,tenant)
    current=subject_binding(db,tenant,actor['id'])
    if current and current.snapshot['active']:
        write(db,tenant,BINDING,{**{k:v for k,v in current.snapshot.items() if k not in {'sequence','bot'}},'active':False},actor=actor['id'])
        log(db,actor,'telegram.bot_link_revoked',{'binding_id':current.id})
    # A revoke also invalidates every previously issued, unconsumed code.
    write(db,tenant,LINK,{'subject':actor['id'],'roles':[],'permissions':[],'token_hash':None,
        'expires_at':aware(now()).isoformat(),'issued_at':aware(now()).isoformat(),'revoked':True},actor=actor['id'])
    return status(db,user)


def consume_link(db,tenant,sender,code):
    if not re.fullmatch(r'[A-Za-z0-9_-]{32}',code):raise HTTPException(403,'Код привязки недействителен или истёк')
    request=latest(db,tenant,LINK,Record.snapshot['token_hash'].as_string()==sha256(code.encode()).hexdigest())
    if request is None or aware(datetime.fromisoformat(request.snapshot['expires_at']))<=aware(now()):raise HTTPException(403,'Код привязки недействителен или истёк')
    current=latest(db,tenant,LINK,Record.snapshot['subject'].as_string()==request.snapshot['subject'])
    if current is None or current.id!=request.id:raise HTTPException(403,'Код привязки заменён или отозван')
    key=identity(BINDING,'claim',request.id)
    if db.get(Record,key):raise HTTPException(403,'Код привязки уже использован')
    prior=latest(db,tenant,BINDING,cast(Record.snapshot['sender'].as_string(),BigInteger)==sender)
    if binding_active(prior):
        active=subject_binding(db,tenant,prior.snapshot['subject'])
        if active and active.id==prior.id and prior.snapshot['subject']!=request.snapshot['subject']:
            raise HTTPException(409,'Этот Telegram уже связан с другим личным входом; сначала отзовите связь')
    if request.snapshot.get('scope') == 'tasks':
        from .task_mentions import employee_actor as task_actor
        person = db.scalar(select(Employee).where(Employee.tenant_id == tenant, Employee.subject == request.snapshot['subject']))
        actor = task_actor(db, person) if person else None
        if not actor: raise HTTPException(403, 'Личный профиль сотрудника недоступен')
    else:
        actor=employee_actor(db,tenant,request.snapshot['subject'],request.snapshot['roles'])
    row=write(db,tenant,BINDING,{'subject':actor['id'],'sender':sender,'chat':sender,'active':True,
        'roles':actor['roles'],'permissions':sorted(permissions(actor)),'link_id':request.id,'scope':request.snapshot.get('scope', 'reports'),
        'expires_at':(aware(now())+timedelta(days=BINDING_DAYS)).isoformat()},key=key,actor=actor['id'])
    log(db,actor,'telegram.bot_linked',{'binding_id':row.id})
    return actor,row


def current_settings(db,tenant):
    row=config.latest(db,tenant)
    settings=config.options(row).model_dump(mode='json')
    legacy=row is None and config.connection(tenant)['ready'] and bool(config.destinations(tenant))
    if legacy:
        targets=list(config.destinations(tenant))
        if len(targets)>10:raise HTTPException(409,'Для переноса старой рассылки сначала ограничьте число серверных адресатов до 10')
        settings.update(enabled=True,targets=targets)
    return settings,row.snapshot['version'] if row else 0,legacy


def summary(settings,legacy=False):
    options=config.ReportOptions.model_validate(settings)
    next_at=datetime.fromisoformat(config.next_run(options)).astimezone(ZoneInfo(options.timezone)) if settings['enabled'] else None
    anchor=config.until_for(options,next_at) if next_at else config.until_for(options)
    window=tg.report_window(anchor,period=options.period,comparison_mode=options.comparison_mode)
    dates=('Ближайший отправляемый период: ' if next_at else 'Предпросмотр на сегодня: ')+str(window.since)+' — '+str(window.until)
    if settings['comparison']:dates+='\nДаты сравнения: '+str(window.previous_since)+' — '+str(window.previous_until)
    frequency=FREQUENCIES[settings['frequency']]
    if settings['frequency']=='weekly':frequency+=' · '+WEEKDAYS[settings['weekday']]
    if settings['frequency']=='monthly':frequency+=' · '+str(settings['monthday'])+'-е (последний день, если месяц короче)'
    return '\n'.join(['<b>'+escape(settings['title'])+'</b>',
        'Рассылка: '+('включена' if settings['enabled'] else 'выключена'),
        'Период: '+PERIODS[settings['period']],
        dates,
        'Сравнение: '+(COMPARISONS[settings['comparison_mode']] if settings['comparison'] else 'выключено'),
        'Состав: '+', '.join(SECTIONS[key] for key in settings['sections']),
        'Площадки: '+', '.join(PROVIDERS[key] for key in settings['providers']),
        'Расписание: '+frequency+' · '+settings['run_time']+' · '+escape(settings['timezone']),
        'Следующий запуск: '+(next_at.strftime('%Y-%m-%d %H:%M')+' · '+escape(options.timezone) if next_at else 'рассылка выключена'),
        'Получателей: '+str(len(settings['targets'])),
        'Лидеров: '+str(settings['top_count'])+' · артикулы '+('показаны' if settings['show_codes'] else 'скрыты'),
        'Неполные данные: '+('отправлять с предупреждением' if settings['send_incomplete'] else 'ждать полной загрузки'),
        *(['Действующая старая рассылка будет перенесена только после сохранения.'] if legacy else [])])


def make_screen(db,tenant,source):
    settings=source['settings'];view=source['view'];buttons=[];actions={}
    def button(label,action,row=None):
        code=str(len(actions));actions[code]=action
        value={'text':label,'callback_data':'r:'+source['id'].replace('-','')+':'+code}
        if row is None:buttons.append([value])
        else:row.append(value)
    def nav(label,view):button(label,{'op':'nav','view':view})
    def setting(label,key,value):button(label,{'op':'set','key':key,'value':value})
    text=summary(settings,source['legacy'])+'\n\nЧерновик. Настройки меняются только после подтверждения сохранения.'
    if view=='home':
        for label,target in [('Сценарий','presets'),('Состав данных','content'),('Период и сравнение','period'),('Расписание','schedule'),('Получатели','targets')]:nav(label,target)
        setting('Выключить рассылку' if settings['enabled'] else 'Включить рассылку','enabled',not settings['enabled'])
    elif view=='presets':
        text='<b>Сценарий отчёта</b>\nПериод, сравнение и частота меняются в черновике. Получатели и включение сохраняются.\n\n'+summary(settings,source['legacy'])
        for preset in config.preset_catalog().items:button(preset.title,{'op':'preset','id':preset.id})
    elif view=='content':
        for key,label in SECTIONS.items():button(('✓ ' if key in settings['sections'] else '○ ')+label,{'op':'toggle','key':'sections','value':key})
        for key,label in PROVIDERS.items():button(('✓ ' if key in settings['providers'] else '○ ')+label,{'op':'toggle','key':'providers','value':key})
        for key,label in [('show_codes','Показывать артикулы'),('send_incomplete','Отправлять неполные данные')]:setting(('✓ ' if settings[key] else '○ ')+label,key,not settings[key])
        setting('Лидеров −1','top_count',max(1,settings['top_count']-1));setting('Лидеров +1','top_count',min(10,settings['top_count']+1))
    elif view=='period':
        for key,label in PERIODS.items():setting(('✓ ' if settings['period']==key else '')+label,'period',key)
        for key,label in COMPARISONS.items():setting(('✓ ' if settings['comparison_mode']==key else '')+label,'comparison_mode',key)
        setting('Выключить сравнение' if settings['comparison'] else 'Включить сравнение','comparison',not settings['comparison'])
    elif view=='schedule':
        for key,label in FREQUENCIES.items():setting(('✓ ' if settings['frequency']==key else '')+label,'frequency',key)
        if settings['frequency']=='weekly':
            for index,label in enumerate(WEEKDAYS):setting(('✓ ' if settings['weekday']==index else '')+label,'weekday',index)
        if settings['frequency']=='monthly':
            setting('День месяца −1','monthday',(settings['monthday']-2)%31+1);setting('День месяца +1','monthday',settings['monthday']%31+1)
        minutes=int(settings['run_time'][:2])*60+int(settings['run_time'][3:])
        for delta,label in [(-60,'Время −1 час'),(60,'Время +1 час'),(-15,'Время −15 минут'),(15,'Время +15 минут')]:
            value=(minutes+delta)%1440;setting(label,'run_time',f'{value//60:02d}:{value%60:02d}')
        for zone in dict.fromkeys([settings['timezone'],'Europe/Moscow','UTC','Asia/Yekaterinburg','Asia/Novosibirsk','Asia/Vladivostok','Asia/Almaty']):
            setting(('✓ ' if settings['timezone']==zone else '')+zone,'timezone',zone)
    elif view=='targets':
        targets=list(config.destinations(tenant).items());page=source.get('page',0);visible=targets[page*10:(page+1)*10]
        text='<b>Получатели</b>\nДоступны только заранее подключённые на сервере чаты. Полные ID не показываются.\n\n'+summary(settings,source['legacy'])
        if not targets:text+='\nНет подключённых адресатов. Добавление чата выполняется на сервере.'
        for key,target in visible:button(('✓ ' if key in settings['targets'] else '○ ')+config.destination_label(target),{'op':'toggle','key':'targets','value':key})
        if page>0:button('Предыдущие получатели',{'op':'page','value':page-1})
        if (page+1)*10<len(targets):button('Следующие получатели',{'op':'page','value':page+1})
    elif view=='preview':
        row=config.latest(db,tenant);actor=config.owner_actor(db,row) if row else source['_actor']
        report=tg.report(db,tenant,config.until_for(config.ReportOptions.model_validate(settings)),settings=config.ReportOptions.model_validate(settings),user=actor)
        html=tg.plain_html(report)
        # Keep complete HTML tags even when an unusually long catalog/name
        # exceeds one Telegram message. Preview never changes delivery state.
        plain=unescape(re.sub(r'<[^>]*>','',html))
        text='<b>Предпросмотр без рассылки адресатам</b>\n'+escape(plain[:3300])
    elif view=='confirm':
        text=summary(settings,source['legacy'])+'\n\nПодтвердите сохранение этих общих настроек. Они применятся к следующему ещё не начатому окну рассылки.'
        button('Подтвердить сохранение',{'op':'commit'})
    elif view=='saved':text=summary(settings)+'\n\n<b>Настройки сохранены.</b> Повторное нажатие старой кнопки не создаёт новую версию.'
    if view!='home':nav('← Главное меню','home')
    if view!='saved':
        nav('Предпросмотр','preview');nav('Сохранить…','confirm')
        button('Отменить изменения',{'op':'reset'})
    return text,{'inline_keyboard':buttons},actions


def new_draft(db,tenant,actor,binding,*,prior=None,settings=None,view='home',page=0):
    latest_settings,version,legacy=current_settings(db,tenant)
    value={'id':str(uuid4()),'root_id':prior.snapshot['root_id'] if prior else str(uuid4()),'binding_id':binding.id,
        'subject':actor['id'],'settings':settings if settings is not None else latest_settings,
        'base_version':prior.snapshot['base_version'] if prior else version,'legacy':prior.snapshot['legacy'] if prior else legacy,
        'view':view,'page':page,'expires_at':(aware(now())+timedelta(seconds=DRAFT_SECONDS)).isoformat()}
    value['settings']=config.ReportOptions.model_validate(value['settings']).model_dump(mode='json')
    text,markup,actions=make_screen(db,tenant,{**value,'_actor':actor})
    value.update(text=text,markup=markup,actions=actions)
    row=write(db,tenant,DRAFT,value,key=value['id'],actor=actor['id'])
    return row


def private_response(sender,text,*,binding=None,markup=None,message_id=None):
    payload={'chat_id':sender,'text':text,'parse_mode':'HTML','link_preview_options':{'is_disabled':True}}
    if markup is not None:payload['reply_markup']=markup
    if message_id is not None:payload['message_id']=message_id
    return {'method':'editMessageText' if message_id is not None else 'sendMessage','payload':payload,'binding_id':binding.id if binding else None}


def draft_response(sender,draft,binding,message_id=None):
    return private_response(sender,draft.snapshot['text'],binding=binding,markup=draft.snapshot['markup'],message_id=message_id)


def callback(db,tenant,sender,query):
    actor,binding=bound_actor(db,tenant,sender)
    data=query.get('data','')
    match=re.fullmatch(r'r:([a-f0-9]{32}):(\d{1,3})',data) if isinstance(data,str) else None
    if not match:raise HTTPException(409,'Кнопка недействительна; откройте /reports')
    current=latest(db,tenant,DRAFT,Record.snapshot['binding_id'].as_string()==binding.id)
    if current is None or current.id!=str(UUID(match[1])) or aware(datetime.fromisoformat(current.snapshot['expires_at']))<=aware(now()):
        raise HTTPException(409,'Кнопка устарела; откройте /reports')
    source=current.snapshot
    row=config.latest(db,tenant);version=row.snapshot['version'] if row else 0
    if version!=source['base_version']:raise HTTPException(409,'Настройки изменились; откройте /reports, чтобы перечитать их')
    action=source['actions'].get(match[2])
    if not isinstance(action,dict):raise HTTPException(409,'Кнопка недействительна')
    settings=dict(source['settings']);view=source['view'];page=source['page'];prior=current
    op=action['op']
    if op=='nav':view=action['view']
    elif op=='page':page=action['value']
    elif op=='set':settings[action['key']]=action['value']
    elif op=='toggle':
        key=action['key'];values=list(settings[key]);value=action['value']
        if value in values:values.remove(value)
        else:values.append(value)
        if key in {'sections','providers'} and not values:raise HTTPException(422,'Оставьте хотя бы один раздел и одну площадку')
        settings[key]=values
    elif op=='preset':
        preset=next((p for p in config.preset_catalog().items if p.id==action['id']),None)
        if preset is None:raise HTTPException(409,'Сценарий изменился; откройте /reports')
        settings.update(preset.settings.model_dump(mode='json'))
    elif op=='reset':prior=None;settings=None;view='home';page=0
    elif op=='commit':
        if view!='confirm':raise HTTPException(409,'Сначала проверьте сводку настроек')
        body=config.SaveSettings.model_validate({**settings,'version':source['base_version'],
            'request_key':identity('telegram-menu-save',source['root_id'])})
        config.save(db,actor,body)
        # Begin a fresh CAS basis after a successful save; any uncertainty in
        # the Telegram response is recovered by /reports, never another write.
        prior=None;settings=None;view='saved';page=0
    else:raise HTTPException(409,'Действие недействительно')
    draft=new_draft(db,tenant,actor,binding,prior=prior,settings=settings,view=view,page=page)
    return draft_response(sender,draft,binding,query['message']['message_id'])


def portal_hint():
    origin=os.environ.get('WEB_ORIGIN','').split(',')[0].rstrip('/')
    url=origin+'/settings/notifications/telegram' if re.fullmatch(r'https?://[A-Za-z0-9.:[\]-]+',origin) else '/settings/notifications/telegram'
    return 'Свяжите личный вход руководителя или администратора с Telegram в разделе настроек портала: '+escape(url)+'\nЗатем отправьте сюда выданную команду /link. Меню открывается командой /reports.'


def input_reply(db,tenant,update,*,cutoff=None):
    query=update.get('callback_query');message=query.get('message') if isinstance(query,dict) else update.get('message')
    source=query if isinstance(query,dict) else message
    if not isinstance(source,dict) or not isinstance(message,dict):return []
    author=source.get('from');chat=message.get('chat')
    if not isinstance(author,dict) or not isinstance(chat,dict):return []
    sender=author.get('id')
    if type(sender) is not int or not 1<=sender<2**52 or type(chat.get('id')) is not int or author.get('is_bot'):return []
    if not isinstance(query,dict) and cutoff and (type(message.get('date')) is not int or message['date']<int(cutoff.timestamp())):return []
    if chat.get('type')!='private' or chat.get('id')!=sender:
        if isinstance(query,dict):return []
        text=message.get('text','')
        if isinstance(text,str) and re.match(r'^/(reports|settings)(?:@\w+)?(?:\s|$)',text):
            return [private_response(chat['id'],'Управление отчётом доступно только в личном чате с ботом. Откройте личный чат и отправьте /reports.')]
        return []
    if message.get('forward_origin') or message.get('via_bot'):return []
    if isinstance(query,dict) and (type(message.get('message_id')) is not int or message['message_id']<=0):
        return [private_response(sender,'Кнопка недействительна; откройте /reports')]
    if isinstance(query,dict) and 'from' in message:
        origin=message['from']
        if not isinstance(origin,dict) or type(origin.get('id')) is not int or origin['id']!=int(bot_id()):
            return [private_response(sender,'Кнопка недействительна; откройте /reports')]
    try:
        with db.begin_nested():
            if isinstance(query,dict):return [callback(db,tenant,sender,query)]
            text=message.get('text','')
            if not isinstance(text,str):return []
            match=re.fullmatch(r'/(link|start)(?:@\w+)?\s+([A-Za-z0-9_-]{32})',text.strip())
            if match:
                actor,binding=consume_link(db,tenant,sender,match[2])
                if binding.snapshot.get('scope') == 'tasks':
                    return [private_response(sender, 'Telegram привязан. Настройте дайджест задач и упоминания в платформе.')]
            elif re.fullmatch(r'/(reports|settings|start)(?:@\w+)?',text.strip()):
                try:actor,binding=bound_actor(db,tenant,sender)
                except HTTPException:return [private_response(sender,portal_hint())]
            else:return []
            draft=new_draft(db,tenant,actor,binding)
            return [draft_response(sender,draft,binding)]
    except HTTPException as error:
        # Only application-generated, bounded messages; never relay transport
        # errors, an update body, a link secret or numeric Telegram identifiers.
        return [private_response(sender,escape(str(error.detail)[:300]))]


def handle_update(engine,tenant,update,*,cutoff=None,lease_id=None):
    if config.bot_tenant()!=tenant:raise HTTPException(403,'Бот не связан с организацией')
    if not isinstance(update,dict) or type(update.get('update_id')) is not int or update['update_id']<0:return []
    try:encoded=json.dumps(update,ensure_ascii=False,allow_nan=False).encode()
    except (ValueError,TypeError,RecursionError):return []
    if len(encoded)>16384:return []
    key=identity(UPDATE,tenant,bot_id(),update['update_id'])
    with Session(engine) as db:
        config.lock_tenant(db,tenant)
        if lease_id and not lease_current(db,tenant,lease_id):return []
        previous=db.get(Record,key)
        if previous:
            checked(previous)
            if previous.snapshot['input_hash']!=sha256(encoded).hexdigest():raise HTTPException(409,'Повтор обновления отличается от сохранённого')
            return []
        # A savepoint ensures a rejected command cannot commit partial linking
        # or draft changes alongside the durable update claim.
        responses=input_reply(db,tenant,update,cutoff=cutoff)
        write(db,tenant,UPDATE,{'update_id':update['update_id'],'input_hash':sha256(encoded).hexdigest(),'handled_at':aware(now()).isoformat()},key=key)
        db.commit();return responses


def acquire_lease(engine,tenant):
    with Session(engine) as db:
        config.lock_tenant(db,tenant);previous=latest(db,tenant,POLL)
        if previous and previous.snapshot['phase'] in {'acquired','cooldown'} and aware(datetime.fromisoformat(previous.snapshot['expires_at']))>aware(now()):return None
        token=str(uuid4())
        since=previous.snapshot.get('network_since') if previous else None
        write(db,tenant,POLL,{'lease_id':token,'phase':'acquired','expires_at':(aware(now())+timedelta(seconds=LEASE_SECONDS)).isoformat(),
            **({'network_since':since} if isinstance(since,str) else {})})
        db.commit();return token


def lease_current(db,tenant,token):
    row=latest(db,tenant,POLL)
    return bool(row and row.snapshot['lease_id']==token and row.snapshot['phase']=='acquired' and aware(datetime.fromisoformat(row.snapshot['expires_at']))>aware(now()))


def release_lease(engine,tenant,token,retry_after_seconds=0,network_since=None):
    with Session(engine) as db:
        config.lock_tenant(db,tenant)
        if lease_current(db,tenant,token):
            write(db,tenant,POLL,{'lease_id':token,'phase':'cooldown' if retry_after_seconds else 'released',
                'expires_at':(aware(now())+timedelta(seconds=retry_after_seconds)).isoformat(),
                **({'network_since':network_since.isoformat()} if network_since else {})});db.commit()


def advance_offset(engine,tenant,token,offset,started_at):
    with Session(engine) as db:
        config.lock_tenant(db,tenant)
        if not lease_current(db,tenant,token):return False
        previous=latest(db,tenant,OFFSET)
        if previous and previous.snapshot['offset']>=offset:return True
        write(db,tenant,OFFSET,{'offset':offset,'started_at':started_at.isoformat()});db.commit();return True


def tick(engine,*,transport=None):
    """Only explicitly enabled polling calls Telegram; never configures a webhook."""
    if not menu_enabled():return {'status':'disabled','handled':0}
    tenant=config.bot_tenant()
    if tenant is None:return {'status':'tenant_not_bound','handled':0}
    if not config.connection(tenant)['ready']:return {'status':'bot_not_connected','handled':0}
    token=acquire_lease(engine,tenant)
    if token is None:
        with Session(engine) as db:previous=latest(db,tenant,POLL)
        if previous and previous.snapshot['phase']=='cooldown':
            delay=max(0,int((aware(datetime.fromisoformat(previous.snapshot['expires_at']))-aware(now())).total_seconds()))
            return {'status':'cooldown','handled':0,'retry_after_seconds':delay}
        return {'status':'leased','handled':0}
    call=transport or tg.call;secret=config.secret_values()['TELEGRAM_BOT_TOKEN'];base=os.environ.get('TELEGRAM_API_URL') or tg.API
    def rpc(method,payload):return call(secret,method,payload,base=base,timeout=5)
    response={'status':'complete','handled':0,'reply_unknown':0}
    retry_after_seconds=0;network_since=None
    def network(code):
        # Keep the first failure time across cycles; report only a lasting outage.
        nonlocal network_since
        with Session(engine) as db:row=latest(db,tenant,POLL)
        raw=row.snapshot.get('network_since') if row else None
        try:network_since=aware(datetime.fromisoformat(raw)) if isinstance(raw,str) else aware(now())
        except ValueError:network_since=aware(now())
        lasting=(aware(now())-network_since).total_seconds()>=NETWORK_GRACE_SECONDS
        return {**response,'status':'poll_failed' if lasting else 'network_retry','diagnostic_code':code}
    try:
        with Session(engine) as db:cursor=latest(db,tenant,OFFSET)
        if cursor is None:
            # Opt-in explicitly transfers the consumer to this poller. Establish
            # the tail only; never answer or execute the last historical input.
            tail=rpc('getUpdates',{'offset':-1,'limit':1,'timeout':1,'allowed_updates':['message','callback_query']})
            offset=max((row['update_id']+1 for row in tail if isinstance(row,dict) and type(row.get('update_id')) is int),default=0)
            advance_offset(engine,tenant,token,offset,aware(now()))
            return {**response,'status':'initialized'}
        started=aware(datetime.fromisoformat(cursor.snapshot['started_at']))
        updates=rpc('getUpdates',{'offset':cursor.snapshot['offset'],'limit':MAX_UPDATES,'timeout':1,'allowed_updates':['message','callback_query']})
        if not isinstance(updates,list) or len(updates)>MAX_UPDATES:raise ValueError('Unexpected update batch')
        for update in sorted(updates,key=lambda item:item.get('update_id',-1) if isinstance(item,dict) else -1):
            if not isinstance(update,dict) or type(update.get('update_id')) is not int:continue
            replies=handle_update(engine,tenant,update,cutoff=started,lease_id=token)
            if not advance_offset(engine,tenant,token,update['update_id']+1,started):return {**response,'status':'lease_expired'}
            query=update.get('callback_query')
            if isinstance(query,dict) and isinstance(query.get('id'),str) and len(query['id'])<=200:
                try:rpc('answerCallbackQuery',{'callback_query_id':query['id']})
                except Exception:response['reply_unknown']+=1
            for reply in replies:
                binding=reply['binding_id']
                if binding:
                    with Session(engine) as db:
                        try:_,current=bound_actor(db,tenant,reply['payload']['chat_id'])
                        except HTTPException:continue
                        if current.id!=binding:continue
                try:rpc(reply['method'],reply['payload'])
                except Exception:response['reply_unknown']+=1
            response['handled']+=1
        return response
    except tg.TelegramError as error:
        if error.status==429:retry_after_seconds=getattr(error,'retry_after_seconds',None) or 30
        code={401:'TELEGRAM_UNAUTHORIZED',403:'TELEGRAM_FORBIDDEN',409:'TELEGRAM_CONFLICT',429:'TELEGRAM_RATE_LIMIT'}.get(error.status,'TELEGRAM_HTTP_ERROR')
        return {**response,'status':'telegram_unavailable','error_code':error.status,'diagnostic_code':code,
            **({'retry_after_seconds':error.retry_after_seconds} if getattr(error,'retry_after_seconds',None) is not None else {})}
    except (TimeoutError,socket.timeout):return network('NETWORK_TIMEOUT')
    except urllib.error.URLError as error:
        return network('NETWORK_TIMEOUT' if isinstance(error.reason,TimeoutError) else 'NETWORK_ERROR')
    except (ValueError,TypeError):return {**response,'status':'poll_failed','diagnostic_code':'INVALID_RESPONSE'}
    except Exception:return {**response,'status':'poll_failed','diagnostic_code':'HANDLER_ERROR'}
    finally:release_lease(engine,tenant,token,retry_after_seconds,network_since)
