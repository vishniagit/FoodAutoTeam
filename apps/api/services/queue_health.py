"""Database queue with per-event savepoints; no broker or external metrics."""
from collections import defaultdict
from datetime import datetime,timedelta,timezone
import re
from fastapi import HTTPException
from sqlalchemy import select,update,or_,and_,text,func
from sqlalchemy.exc import DBAPIError,IntegrityError
from sqlalchemy.orm import Session
from ..models import SKU,Task,Rule,now
from ..workspace_models import OutboxEvent,Employee,IntegrationAccount
from ..queue_models import QueueSettings,QueueDelivery,WorkerCycle
from ..marketplace_work_models import MarketplaceAccount,MarketplaceStream,MarketplaceJob
from ..autopilot_models import AutopilotPolicy
from ..opex_models import CashRule,CashRecurring
from ..workspace_v2_models import WorkspaceTaskSchedule,WorkspaceSignalRule
from ..discovery_models import DiscoveryPolicy
from ..digest_models import DigestSchedule
from ..pnl_models import PnlMonth
from ..warehouse_stock_models import IntegrationKey,OnecStockSettings
from .onec_stock import freshness

DEFAULTS={'batch_size':100,'max_attempts':5,'max_requeues':3,'retry_seconds':30,'retry_cap_seconds':300,'heartbeat_stale_seconds':90}
ERROR_CODES={'DOMAIN_VALIDATION','INVALID_EVENT','DATA_CONFLICT','DATABASE_ERROR','HANDLER_ERROR','WORKER_ERROR',
    'TELEGRAM_UNAUTHORIZED','TELEGRAM_FORBIDDEN','TELEGRAM_CONFLICT','TELEGRAM_RATE_LIMIT','TELEGRAM_HTTP_ERROR',
    'NETWORK_TIMEOUT','NETWORK_ERROR','INVALID_RESPONSE'}
STAGE_LABELS={
    'anomalies':'Резкие скачки и падения', 'marketing':'Календарь рекламы и короткие ссылки',
    'scheduler':'Правила и напоминания','delivery':'События системы','scan':'Проверка исключений',
    'digests':'Сводки','sales_signals':'Сигналы продаж','forecast_quality':'Качество прогнозов',
    'personal_delivery':'Личные уведомления','automatic_capture':'Периодические снимки',
    'marketplace':'Обработка данных площадок','workspace_signals':'Контроль рабочих блоков',
    'recurring':'Регулярные задачи','discovery':'Исследования','lifecycle':'Сроки хранения',
    'autopilot_deferral':'Возврат отложенных решений',
    'autopilot':'Автоматические сценарии','telegram_reports':'Отчёты Telegram','telegram_menu':'Меню Telegram',
    'onec_freshness':'Актуальность склада фулфилмента','financial_validation':'Проверка P&L',
    'platform_snapshots':'Снимки экранов платформы', 'marketplace_analytics':'Аналитика площадок',
    'system_health':'Состояние платформы', 'external_webhooks':'Доставка вебхуков',
    'external_push':'Браузерные уведомления'}


def stage_observation(stage,result,started,finished,code=''):
    """Allowlisted diagnostics only: never persist a handler payload or exception text."""
    result=result if isinstance(result,dict) else {}
    status=result.get('status')
    if not code and stage=='telegram_menu' and status in {'telegram_unavailable','poll_failed'}:
        code=result.get('diagnostic_code') if result.get('diagnostic_code') in ERROR_CODES else 'HANDLER_ERROR'
    if not code and result.get('failed') and stage!='delivery':code='HANDLER_ERROR'
    state='failed' if code else 'disabled' if status=='disabled' else 'unconfigured' if status in {
        'tenant_not_bound','bot_not_connected','not_configured'} else 'waiting' if status in {'leased','lease_expired','busy','cooldown','waiting_for_sales','network_retry'} else 'succeeded'
    output={'status':state,'started_at':utc(started).isoformat(),'finished_at':utc(finished).isoformat(),
        'duration_ms':max(0,int((utc(finished)-utc(started)).total_seconds()*1000)),
        'error_code':code if code in ERROR_CODES else ''}
    http=result.get('error_code')
    if stage=='telegram_menu' and type(http) is int and 100<=http<=599:output['http_status']=http
    retry=result.get('retry_after_seconds')
    if type(retry) is int and 0<=retry<=86400:output['retry_after_seconds']=retry
    return output


def stage_health(latest,instant,stale_seconds):
    saved=(latest.summary or {}).get('stages',{}) if latest else {}
    result=[]
    for name,label in STAGE_LABELS.items():
        record=saved.get(name,{})
        finished=record.get('finished_at')
        try:age=max(0,int((instant-utc(datetime.fromisoformat(finished))).total_seconds())) if finished else None
        except (ValueError,TypeError):age=None
        status=record.get('status','unknown')
        if age is not None and age>stale_seconds:status='stale'
        result.append({'stage':name,'label':label,**record,'status':status,'age_seconds':age,
            'next_check_at':(utc(latest.finished_at or latest.started_at)+timedelta(seconds=15)).isoformat() if latest and record else None})
    return result



def utc(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def error_code(error):
    if isinstance(error,HTTPException):return 'DOMAIN_VALIDATION'
    if isinstance(error,(ValueError,TypeError,KeyError)):return 'INVALID_EVENT'
    if isinstance(error,IntegrityError):return 'DATA_CONFLICT'
    if isinstance(error,DBAPIError):return 'DATABASE_ERROR'
    return 'HANDLER_ERROR'


def settings_dict(row):
    return {**{key:getattr(row,key) if row else value for key,value in DEFAULTS.items()},'version':row.version if row else 0}


def event_type(value):return value if re.fullmatch(r'[a-z][a-z0-9_.]{0,79}',value or '') else 'unclassified'


def process_batch(db,handler,instant=None,limit=100):
    instant=utc(instant or now());limit=min(100,max(1,limit))
    if db.bind.dialect.name=='postgresql':db.execute(text('SELECT pg_advisory_xact_lock(734560321)'))
    candidates=list(db.scalars(select(OutboxEvent).outerjoin(QueueDelivery,and_(
        QueueDelivery.event_id==OutboxEvent.id,QueueDelivery.tenant_id==OutboxEvent.tenant_id))
        .where(OutboxEvent.processed_at.is_(None),or_(QueueDelivery.id.is_(None),and_(
            QueueDelivery.state.in_(['pending','retry']),or_(QueueDelivery.next_attempt_at.is_(None),QueueDelivery.next_attempt_at<=instant))))
        .order_by(OutboxEvent.created_at,OutboxEvent.id).limit(limit).with_for_update(of=OutboxEvent,skip_locked=True)))
    configs={};tenant_counts=defaultdict(int);totals={'processed':0,'failed':0,'dead':0,'selected':len(candidates)}
    by_tenant=defaultdict(lambda:{'processed':0,'failed':0,'dead':0})
    for event in candidates:
        if event.tenant_id not in configs:
            configs[event.tenant_id]=settings_dict(db.scalar(select(QueueSettings).where(QueueSettings.tenant_id==event.tenant_id)))
        config=configs[event.tenant_id]
        if tenant_counts[event.tenant_id]>=config['batch_size']:continue
        tenant_counts[event.tenant_id]+=1
        delivery=db.scalar(select(QueueDelivery).where(QueueDelivery.tenant_id==event.tenant_id,
            QueueDelivery.event_id==event.id).with_for_update())
        if delivery is None:
            delivery=QueueDelivery(tenant_id=event.tenant_id,event_id=event.id);db.add(delivery);db.flush()
        if delivery.attempts>=config['max_attempts']:
            delivery.state='dead';delivery.next_attempt_at=None;delivery.version+=1
            totals['dead']+=1;by_tenant[event.tenant_id]['dead']+=1
            continue
        try:
            with db.begin_nested():
                won=db.execute(update(OutboxEvent).where(OutboxEvent.id==event.id,OutboxEvent.tenant_id==event.tenant_id,
                    OutboxEvent.processed_at.is_(None)).values(processed_at=instant),execution_options={'synchronize_session':False})
                if not won.rowcount:continue
                handler(db,event)
                db.flush()
        except Exception as error:
            if isinstance(error,DBAPIError) and error.connection_invalidated:raise
            delivery.attempts+=1;delivery.total_attempts+=1;delivery.version+=1
            delivery.last_error_code=error_code(error)
            delivery.state='dead' if delivery.attempts>=config['max_attempts'] else 'retry'
            delivery.next_attempt_at=None if delivery.state=='dead' else instant+timedelta(seconds=min(
                config['retry_cap_seconds'],config['retry_seconds']*2**(delivery.attempts-1)))
            totals['failed']+=1;by_tenant[event.tenant_id]['failed']+=1
            if delivery.state=='dead':totals['dead']+=1;by_tenant[event.tenant_id]['dead']+=1
        else:
            delivery.attempts+=1;delivery.total_attempts+=1;delivery.version+=1
            delivery.state='processed';delivery.next_attempt_at=None;delivery.last_error_code=''
            totals['processed']+=1;by_tenant[event.tenant_id]['processed']+=1
    return {**totals,'tenants':dict(by_tenant),'global_candidate_cap':100,
        'fairness':'Oldest eligible first; the global candidate cap can delay other tenants under a large backlog'}


def begin_cycle(engine,tenant_ids=None,instant=None):
    instant=utc(instant or now())
    with Session(engine) as db:
        if tenant_ids is None:
            tenant_ids=set()
            from ..digest_models import DigestSchedule
            for model in (SKU,Task,Rule,OutboxEvent,Employee,IntegrationAccount,QueueSettings,DigestSchedule,IntegrationKey,OnecStockSettings):
                tenant_ids.update(db.scalars(select(model.tenant_id).distinct()))
        result={}
        for tenant in sorted(set(tenant_ids)):
            row=WorkerCycle(tenant_id=tenant,started_at=instant);db.add(row);db.flush();result[tenant]=row.id
        db.commit();return result


def finish_cycle(engine,cycles,success,error=None,tenant_summaries=None,instant=None,stages=None):
    instant=utc(instant or now())
    code=error_code(error) if isinstance(error,Exception) else error if error in ERROR_CODES else 'WORKER_ERROR'
    with Session(engine) as db:
        for tenant,identity in cycles.items():
            row=db.scalar(select(WorkerCycle).where(WorkerCycle.id==identity,WorkerCycle.tenant_id==tenant,
                WorkerCycle.status=='running').with_for_update())
            if not row:continue
            row.finished_at=instant;row.status='succeeded' if success else 'failed';row.error_code='' if success else code
            provided=(tenant_summaries or {}).get(tenant,{})
            row.summary={key:value for key,value in provided.items() if key in {'processed','failed','dead'}
                and isinstance(value,int) and value>=0}
            if stages is not None:
                previous=db.scalar(select(WorkerCycle).where(WorkerCycle.tenant_id==tenant,WorkerCycle.id!=identity,
                    WorkerCycle.finished_at.is_not(None)).order_by(WorkerCycle.started_at.desc()).limit(1))
                prior=(previous.summary or {}).get('stages',{}) if previous else {}
                observations={}
                for name,entry in stages.items():
                    if name not in STAGE_LABELS or not isinstance(entry,dict):continue
                    item={key:value for key,value in entry.items() if key in {
                        'status','started_at','finished_at','duration_ms','error_code','http_status','retry_after_seconds'}}
                    item['last_success_at']=item.get('finished_at') if item.get('status')=='succeeded' else prior.get(name,{}).get('last_success_at')
                    previous=prior.get(name,{})
                    item['last_failure_at']=item.get('finished_at') if item.get('status')=='failed' else previous.get('last_failure_at')
                    # Keep a bounded reason across arbitrarily many cooldown or
                    # unconfigured cycles; the ten-row API history is not durable state.
                    failure_code=item.get('error_code') if item.get('status')=='failed' else previous.get('last_failure_code')
                    failure_http=item.get('http_status') if item.get('status')=='failed' else previous.get('last_failure_http_status')
                    if not failure_code and previous.get('status')=='failed':
                        failure_code=previous.get('error_code');failure_http=previous.get('http_status')
                    item['last_failure_code']=failure_code if failure_code in ERROR_CODES else None
                    item['last_failure_http_status']=failure_http if type(failure_http) is int and 100<=failure_http<=599 else None
                    observations[name]=item
                row.summary={**row.summary,'stages':observations}
        db.commit()


def health(db,tenant,instant=None):
    instant=utc(instant or now());config=settings_dict(db.scalar(select(QueueSettings).where(QueueSettings.tenant_id==tenant)))
    cycles=list(db.scalars(select(WorkerCycle).where(WorkerCycle.tenant_id==tenant).order_by(WorkerCycle.started_at.desc(),WorkerCycle.id).limit(10)))
    latest=cycles[0] if cycles else None
    beat=utc(latest.finished_at or latest.started_at) if latest else None
    age=max(0,int((instant-beat).total_seconds())) if beat else None
    conditions=[OutboxEvent.tenant_id==tenant,OutboxEvent.processed_at.is_(None)]
    joined=and_(QueueDelivery.event_id==OutboxEvent.id,QueueDelivery.tenant_id==OutboxEvent.tenant_id)
    pending_count=db.scalar(select(func.count()).select_from(OutboxEvent).where(*conditions))
    oldest=db.scalar(select(func.min(OutboxEvent.created_at)).where(*conditions))
    types=list(db.execute(select(OutboxEvent.event_type,func.count()).where(*conditions)
        .group_by(OutboxEvent.event_type).order_by(OutboxEvent.event_type).limit(101)))
    by_type=defaultdict(int)
    for kind,count in types[:100]:by_type[event_type(kind)]+=count
    retry=db.scalar(select(func.count()).select_from(OutboxEvent).join(QueueDelivery,joined)
        .where(*conditions,QueueDelivery.state=='retry'))
    dead_count=db.scalar(select(func.count()).select_from(OutboxEvent).join(QueueDelivery,joined)
        .where(*conditions,QueueDelivery.state=='dead'))
    dead_rows=list(db.execute(select(QueueDelivery,OutboxEvent.event_type).join(OutboxEvent,joined)
        .where(*conditions,QueueDelivery.state=='dead').order_by(QueueDelivery.created_at,QueueDelivery.id).limit(100)))
    dead=[{'id':delivery.id,'event_id':delivery.event_id,'event_type':event_type(kind),
        'attempts':delivery.attempts,'total_attempts':delivery.total_attempts,'error_code':delivery.last_error_code,
        'requeues':delivery.requeues,'version':delivery.version} for delivery,kind in dead_rows]
    return {'settings':config,'as_of':instant.isoformat(),'backend':'database_local_subscriber','worker':{
        'status':'unknown' if latest is None else 'stale' if age>config['heartbeat_stale_seconds'] else latest.status,
        'age_seconds':age,'latest_error_code':latest.error_code if latest else None,
        'stages':stage_health(next((row for row in cycles if (row.summary or {}).get('stages')),latest),instant,config['heartbeat_stale_seconds']),
        'cycles':[{'id':row.id,'started_at':row.started_at,'finished_at':row.finished_at,'status':row.status,
            'error_code':row.error_code,'summary':row.summary} for row in cycles]},
        'automation':automation_readiness(db,tenant,instant),
        'outbox':{'pending':pending_count,'retry':retry,'dead':dead_count,
            'oldest_age_seconds':max(0,int((instant-utc(oldest)).total_seconds())) if oldest else None,
            'by_type':dict(sorted(by_type.items())),'event_types_truncated':len(types)>100,'dead_letters':dead,'dead_letters_truncated':dead_count>100},
        'limitations':'Local database queue; global candidate cap 100, oldest eligible first, no guaranteed tenant fairness. Heartbeat is a recorded cycle across worker instances, not proof of host liveness. No Redis/Celery or external monitoring. Worker cycle metadata is retained without automatic deletion; configure technical retention before sustained large-scale operation (about 5760 cycles/day/tenant at 15-second cadence).'}


def automation_readiness(db,tenant,instant):
    """Configuration and source observations, never a claim that reports are reconciled."""
    streams=[]
    for stream,account in db.execute(select(MarketplaceStream,MarketplaceAccount).join(MarketplaceAccount,
        and_(MarketplaceAccount.id==MarketplaceStream.account_id,MarketplaceAccount.tenant_id==MarketplaceStream.tenant_id))
        .where(MarketplaceStream.tenant_id==tenant).order_by(MarketplaceAccount.provider,MarketplaceStream.kind)):
        job=db.scalar(select(MarketplaceJob).where(MarketplaceJob.tenant_id==tenant,MarketplaceJob.stream_id==stream.id,
            MarketplaceJob.status.in_(['queued','running','retry'])).order_by(MarketplaceJob.created_at.desc()).limit(1))
        retry_at=job.next_attempt_at if job and job.status=='retry' else stream.next_request_at
        waiting=bool(retry_at and utc(retry_at)>instant)
        late=bool(stream.next_run_at and utc(stream.next_run_at)<instant-timedelta(seconds=90))
        state='disabled' if not stream.enabled else 'waiting' if waiting else 'attention' if stream.error else 'running' if job and job.status=='running' else 'overdue' if late else 'never_loaded' if not stream.last_success_at else 'current'
        streams.append({'provider':account.provider,'kind':stream.kind,'enabled':stream.enabled,'status':state,
            'last_success_at':stream.last_success_at,'next_run_at':stream.next_run_at,'retry_at':retry_at,
            'has_error':bool(stream.error)})
    def count(model,*conditions):return db.scalar(select(func.count()).select_from(model).where(model.tenant_id==tenant,*conditions)) or 0
    rules=count(CashRule)
    finance_modes={mode:count(AutopilotPolicy,AutopilotPolicy.kind=='finance',AutopilotPolicy.mode==mode) for mode in ('observe','approval','auto')}
    finance_policies=sum(finance_modes.values())
    content_active=count(WorkspaceSignalRule,WorkspaceSignalRule.code=='S9',WorkspaceSignalRule.mode=='active')
    content_observe=count(WorkspaceSignalRule,WorkspaceSignalRule.code=='S9',WorkspaceSignalRule.mode=='observe')
    digests=count(DigestSchedule,DigestSchedule.enabled.is_(True),or_(DigestSchedule.daily_enabled.is_(True),DigestSchedule.weekly_enabled.is_(True)))
    modules=[
        {'module':'catalog','label':'Каталог и себестоимость','owner':'Закупки','automation':'Проверки упаковки, цен и себестоимости','href':'/products','status':'controlled','result':'Недостающие значения требуют подтверждения; проверяйте задачи качества.'},
        {'module':'supply','label':'Закупки и склад','owner':'Закупки','automation':'Сигналы запасов и контроль входящих остатков','href':'/settings/onec','status':freshness(db,tenant,instant)['status'],'result':'Склад фулфилмента обновляется входящим полным снимком; получение и дата данных проверяются отдельно.'},
        {'module':'marketplaces','label':'Продажи и отчёты площадок','owner':'Продажи','automation':'Загрузка по настроенным расписаниям','href':'/settings/integrations','status':'configured' if any(row['enabled'] for row in streams) else 'unconfigured','result':'Полнота финансового периода проверяется в P&L; выключенный необязательный поток не означает сбой.'},
        {'module':'cash','label':'Банк и классификация денег','owner':'Финансы','automation':'Подтверждённые правила классификации','href':'/finance/cashflow','status':'configured' if rules else 'unconfigured','result':f'Активных правил: {rules}. Банковские файлы загружаются вручную; неоднозначные статьи требуют решения.'},
        {'module':'expenses','label':'Согласование расходов','owner':'Руководитель / финансы','automation':'Начисление согласованного и подтверждённого расхода в P&L','href':'/finance/requests','status':'controlled','result':'Создание, согласование и подтверждение услуги выполняет ответственный; аванс не создаёт расход.'},
        {'module':'pnl','label':'Финансовые отчёты','owner':'Финансы','automation':'Расчёт по текущим источникам и проверка полноты','href':'/finance/pnl/readiness','status':'configured' if count(PnlMonth) else 'unconfigured','result':'Сохранённые месяцы: '+str(count(PnlMonth))+'. Рабочий расчёт, проверка человеком, сверка и закрытие оцениваются отдельно.'},
        {'module':'forecast','label':'Планы и денежный календарь','owner':'Финансы','automation':'Согласованные обязательства и повторяющиеся платежи','href':'/finance/calendar','status':'configured' if count(CashRecurring,CashRecurring.starts_on<=instant.date(),CashRecurring.ends_on>=instant.date()) else 'unconfigured','result':'План без точного дня платежа не добавляется в недельный остаток денег.'},
        {'module':'crm','label':'B2B и исполнение','owner':'Продажи','automation':'Сигналы сроков заказов и оплаты','href':'/sales/b2b','status':'controlled','result':'Автоматические сигналы проверяют сроки; фактические статусы и платежи подтверждает ответственный.'},
        {'module':'workspace','label':'Задачи, процессы и команда','owner':'Руководитель','automation':'Сигналы исключений и регулярные задачи','href':'/tasks','status':'configured' if count(WorkspaceTaskSchedule,WorkspaceTaskSchedule.active.is_(True)) else 'controlled','result':'Активных регулярных расписаний: '+str(count(WorkspaceTaskSchedule,WorkspaceTaskSchedule.active.is_(True)))+'. Исключения обновляют существующие задачи.'},
        {'module':'autopilot','label':'Автоматические финансовые сценарии','owner':'Финансы','automation':'Только явно настроенные и согласованные правила','href':'/operations/autopilot','status':'configured' if finance_modes['auto'] or finance_modes['approval'] else 'observing' if finance_policies else 'unconfigured','result':f"Политик наблюдения: {finance_modes['observe']}; с согласованием: {finance_modes['approval']}; автоматических: {finance_modes['auto']}. Исполнение дополнительно зависит от лимитов, доступа и актуальности источников."},
        {'module':'discovery','label':'Исследования и новые идеи','owner':'Продакт-менеджер','automation':'Поиск и подготовка досье по явно настроенной политике','href':'/products/discovery','status':'configured' if count(DiscoveryPolicy,DiscoveryPolicy.enabled.is_(True)) else 'unconfigured','result':'Включённых политик исследований: '+str(count(DiscoveryPolicy,DiscoveryPolicy.enabled.is_(True)))+'. Внешний поиск требует подключённого провайдера и лимита; запуск обработчика не подтверждает факты исследования.'},
        {'module':'development','label':'Разработка новых продуктов','owner':'Продакт-менеджер / закупки','automation':'Досье, образцы, поставщики и подготовка запуска','href':'/products/development','status':'manual','result':'Исполнители заполняют основания и согласовывают этапы. Автоматическое принятие образца, товара или условий не включается.'},
        {'module':'design','label':'Дизайн и макеты','owner':'Дизайнер / продакт-менеджер','automation':'Версии макетов, замечания и согласование','href':'/products/design','status':'manual','result':'Наличие инструментов подготовки не означает готовый макет. Проверка содержания и выпуск требуют решения ответственного.'},
        {'module':'content','label':'Карточки и контент','owner':'Продакт-менеджер / дизайнер','automation':'Проверка ошибок карточки товара','href':'/products/content','status':'configured' if content_active else 'observing' if content_observe else 'unconfigured','result':f'Активных правил карточек: {content_active}; наблюдающих: {content_observe}. Исправления и публикация на площадке требуют отдельного согласования.'},
        {'module':'notifications','label':'Уведомления и отчёты','owner':'Руководитель / администратор','automation':'Доставка личных уведомлений и настроенных сводок','href':'/settings/notifications','status':'configured' if digests else 'unconfigured','result':f'Включённых расписаний внутренних сводок: {digests}. Параметры Telegram задаются отдельно; состояние доставки и меню показано среди обработчиков.'},
    ]
    flow={
        'catalog':('Карточки товаров и версии себестоимости','Ручное подтверждение упаковки и стоимости'),
        'supply':('Поставщики, приёмка и полный входящий снимок 1С','Заказы и фактическую приёмку подтверждает ответственный'),
        'marketplaces':('Подключённые кабинеты и разрешённые потоки','Маппинг и неоднозначные данные подтверждает ответственный'),
        'cash':('Загруженный банковский файл и журнал операций','Новые статьи и спорные сопоставления решает финансист'),
        'expenses':('Заявка, основание и документы по услуге','Руководитель согласует; получение услуги подтверждается отдельно'),
        'pnl':('Начисления, отчёты площадок, себестоимость и ручные основания','Финансист проверяет; руководитель закрывает месяц'),
        'forecast':('Платежи и согласованные обязательства','Начальные остатки и полноту платежей подтверждает финансист'),
        'crm':('B2B-заказы, отгрузки и связи с платежами','Условия заказа и фактическое исполнение подтверждает менеджер'),
        'workspace':('События процессов и регулярные расписания','Ответственные принимают результаты задач и согласований'),
        'autopilot':('Явно настроенные политики и подтверждённые источники','По режиму политики; наблюдение не исполняет действий'),
        'discovery':('Задание исследования и подключённые источники','Выбор идеи и достоверность досье подтверждает продакт-менеджер'),
        'development':('Досье продукта, образцы и данные поставщиков','Ключевые этапы и запуск утверждает ответственный'),
        'design':('Задание, файлы макета и версии','Макет выпускается после согласования'),
        'content':('Карточки каталога и данные площадок','Редактирование и внешняя публикация — отдельные действия'),
        'notifications':('Системные события и настроенные расписания','Расписание и состав отчёта задаёт уполномоченный пользователь'),
    }
    modules=[{**item,'source':flow[item['module']][0],'approval':flow[item['module']][1]} for item in modules]
    return {'streams':streams,'modules':modules,'onec_stock':freshness(db,tenant,instant),
        'meaning':'Цикл подтверждает запуск обработчиков. Актуальность источников, проверка сумм и согласования оцениваются отдельно.'}
