"""Report catalogue values, durable personal summaries and AI estimates.

Reuse existing jobs/audit/budgets; estimates never reserve or call a provider.
"""
from datetime import timedelta
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, func, and_
from ..models import Audit, SKU, now
from ..ai_models import AIBudget, AIMonthLedger, AICall
from ..ai_job_models import AIJob
from ..report_models import SavedReport, FactSKUDay
from ..report_schemas import Query
from . import reports_v3 as reports, ai_jobs
from .ai_gateway import amount, scopes, user_key


def filter_values(db, user, source, dimension, since, until):
    catalog = reports.catalog(db, user, source)
    available = {d['key'] for d in catalog['dimensions'] if d.get('available', True)}
    if dimension not in available:
        raise HTTPException(422, 'Измерение недоступно для фильтра')
    if until < since or (until - since).days > 732:
        raise HTTPException(422, 'Период от 1 до 733 дней')
    if source == 'system':
        expr = reports.expression(db, dimension)
        q = select(expr).select_from(FactSKUDay).outerjoin(SKU, and_(SKU.id == FactSKUDay.sku_id, SKU.tenant_id == FactSKUDay.tenant_id))
        values = list(db.scalars(q.where(FactSKUDay.tenant_id == user['tenant_id'], FactSKUDay.day >= since,
            FactSKUDay.day <= until).distinct().order_by(expr).limit(501)))
        names = {}
        if dimension == 'sku':
            names = {r.id: f'{r.name} · {r.code}' for r in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_([v for v in values if v is not None])))}
        elif dimension == 'provider':
            names = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}
        def label(v):
            if dimension in ('day','week','month') and v is not None:
                from datetime import date
                return date.fromisoformat(str(v)[:10]).strftime('%d.%m.%Y')
            if dimension=='sku' and v is not None and v not in names:return 'Товар без названия'
            return names.get(v, v.strftime('%d.%m.%Y') if hasattr(v, 'strftime') else str(v)) if v is not None else 'Без значения'
        return {'items': [{'value': str(v) if v is not None else None, 'label': label(v)} for v in values[:500]], 'truncated': len(values)>500}
    from . import ai_tables as tables
    obj, _ = reports.ai_columns(db, user, source)
    values = {}; cursor = None
    for _ in range(25):
        page = tables.get_rows(db, user, obj, [], [], 500, cursor)
        for row in page['items']:
            value = row['cells'].get(dimension)
            import json
            values[json.dumps(value, ensure_ascii=False, sort_keys=True)] = value
        cursor = page.get('next_cursor')
        if not cursor or len(values)>500: break
    return {'items': [{'value': v, 'label': str(v) if v is not None else 'Без значения'} for _, v in sorted(values.items())[:500]],
            'truncated': bool(cursor) or len(values)>500}


def estimate(db, user, task, rows=1, batches=1):
    if ai_jobs.spec(task).permission not in ai_jobs.permissions(user):
        raise HTTPException(403, 'Недостаточно прав на ИИ-задачу')
    remaining = []
    month = now().strftime('%Y-%m')  # Exactly the gateway accounting month.
    for scope, key in scopes(task, user_key(user['id'])):
        budget = db.scalar(select(AIBudget).where(AIBudget.tenant_id==user['tenant_id'], AIBudget.scope==scope, AIBudget.scope_key==key))
        ledger = db.scalar(select(AIMonthLedger).where(AIMonthLedger.tenant_id==user['tenant_id'], AIMonthLedger.scope==scope, AIMonthLedger.scope_key==key, AIMonthLedger.month==month))
        limit = budget.monthly_limit_units if budget else ai_jobs.units(ai_jobs.NOMINAL_LIMIT)
        used = ledger.spent_units + ledger.reserved_units if ledger else 0
        pending = db.scalar(select(func.count()).select_from(AIJob).where(AIJob.tenant_id==user['tenant_id'], ((AIJob.status=='queued') | ((AIJob.status=='running') & AIJob.call_id.is_(None))),
            AIJob.task_code==task if scope=='task' else True, AIJob.requested_by==user['id'] if scope=='user' else True))
        remaining.append(max(Decimal(0), amount(limit-used)-ai_jobs.ESTIMATE*pending))
    daily_used=db.scalar(select(func.count()).select_from(AIJob).where(AIJob.tenant_id==user['tenant_id'],AIJob.created_at>=now()-timedelta(days=1)))
    cost = ai_jobs.ESTIMATE*batches
    route = ai_jobs.route(db, user['tenant_id'], ai_jobs.spec(task))
    reason = 'Нет пустых ячеек' if not rows else 'Достигнут суточный лимит ИИ-запросов' if daily_used+batches>ai_jobs.daily_limit() else 'ИИ-функция выключена' if route is None or not route.enabled else 'ИИ-бюджет исчерпан' if cost>min(remaining) else None
    return {'rows':rows,'batches':batches,'estimated_cost':str(cost),'budget_remaining':str(min(remaining)), 'ready':reason is None, 'reason':reason}


def summaries(db, user, identity):
    obj=reports.document(db, user, SavedReport, identity)
    jobs = db.scalars(select(AIJob).where(AIJob.tenant_id==user['tenant_id'], AIJob.requested_by==user['id'],
        AIJob.task_code=='report_summary', AIJob.subject_id.like(identity+':%')).order_by(AIJob.created_at.desc(),AIJob.id.desc()).limit(50))
    events = db.scalars(select(Audit).where(Audit.tenant_id==user['tenant_id'], Audit.actor==user['id'],
        Audit.action=='reports.summary_requested', Audit.detail['report_id'].as_string()==identity).order_by(Audit.created_at))
    contexts = {e.detail['job_id']:e.detail for e in events}
    items = []
    for job in jobs:
        if job.subject_id.rpartition(':')[0] != identity: continue
        context = contexts.get(job.id)
        if not context:
            if job.subject_id.rpartition(':')[2] != str(obj.version): continue
            context={'query':obj.query}  # Exact version still identifies the original saved query.
        try:
            reports.validate(db,user,Query.model_validate(context['query']))
        except HTTPException as exc:
            if exc.status_code in (403,404,422): continue
            raise
        call = db.scalar(select(AICall).where(AICall.tenant_id==user['tenant_id'], AICall.id==job.call_id)) if job.call_id else None
        items.append({'job':ai_jobs.present(job),'report_version':int(job.subject_id.rpartition(':')[2]),
            'period':context['query']['period'],'cost':str(call.actual_cost) if call else None})
    return {'items':items}


def delivery_preview(db, user, identity):
    from . import report_schedules as schedules
    from ..report_models import ReportSchedule
    schedules.config.authorize(user)
    obj = reports.document(db,user,SavedReport,identity,True)
    schedule = db.scalar(select(ReportSchedule).where(ReportSchedule.tenant_id==user['tenant_id'],ReportSchedule.report_id==identity))
    if schedule is None or not schedule.settings.get('targets'):
        raise HTTPException(409,'Сначала сохраните расписание с получателями')
    destinations = schedules.config.connection(user['tenant_id'])
    keys = schedules.config.destinations(user['tenant_id'])
    targets = schedule.settings['targets']
    if not destinations['ready'] or any(t not in keys for t in targets):
        raise HTTPException(409,'Получатели или бот недоступны')
    result = reports.execute(db,user,schedules.window(Query.model_validate(obj.query),schedule,now()))
    labels = {v['key']:v['label'] for v in destinations['destinations']}
    return {'text':schedules.message(obj,result),'period':result['period'],'targets':[{'key':t,'label':labels.get(t,'Telegram')} for t in targets], 'version':obj.version}


def deliveries(db, user, identity):
    from . import report_schedules as schedules
    from ..report_models import ReportDelivery
    schedules.config.authorize(user)
    reports.document(db,user,SavedReport,identity,True)
    records=list(db.scalars(select(ReportDelivery).where(ReportDelivery.tenant_id==user['tenant_id'],ReportDelivery.report_id==identity)
        .order_by(ReportDelivery.created_at.desc(),ReportDelivery.id.desc()).limit(100)))
    labels={v['key']:v['label'] for v in schedules.config.connection(user['tenant_id']).get('destinations',[])}
    tests={a.detail['delivery_id']:a.detail.get('target_key') for a in db.scalars(select(Audit).where(Audit.tenant_id==user['tenant_id'],
        Audit.action=='reports.delivery_test_requested',Audit.detail['report_id'].as_string()==identity))}
    return {'items':[{'id':r.id,'created_at':r.created_at,'status':r.status,'error':r.error,
        'target':('Тест · ' if r.target.startswith('test:') else '')+labels.get(tests.get(r.id,r.target),'Telegram')} for r in records]}



def test_delivery(db, user, identity, request_key, version):
    """Durable claim before transport. Reusing a key never retries an unknown send."""
    from hashlib import sha256
    from . import report_schedules as schedules
    from .audit import log
    from ..report_models import ReportDelivery
    schedules.config.authorize(user)
    schedules.config.lock_tenant(db,user['tenant_id'])
    preview = delivery_preview(db,user,identity)
    report_version = preview['version']
    if report_version != version: raise HTTPException(409,'Отчёт изменился после предпросмотра')
    for target in preview['targets']:
        schedules.config.lock_tenant(db,user['tenant_id'])
        slot = 'test:' + sha256((user['id']+':'+str(request_key)+':'+target['key']).encode()).hexdigest()[:54]
        prior = db.scalar(select(ReportDelivery).where(ReportDelivery.tenant_id==user['tenant_id'],ReportDelivery.report_id==identity,ReportDelivery.target==slot))
        if prior: continue
        from zoneinfo import ZoneInfo
        delivery = ReportDelivery(tenant_id=user['tenant_id'],report_id=identity,occurrence=now().astimezone(ZoneInfo('Europe/Moscow')).date(),target=slot,status='claimed')
        db.add(delivery); db.flush()
        log(db,user,'reports.delivery_test_requested',{'report_id':identity,'delivery_id':delivery.id,'target_key':target['key'],'version':report_version})
        db.commit()
        try:
            # Recheck source ACL and saved settings after claiming and before send.
            from types import SimpleNamespace
            current_user = schedules.config.owner_actor(db,SimpleNamespace(tenant_id=user['tenant_id'],snapshot=schedules.authority(user)))
            current = delivery_preview(db,current_user,identity)
            if current['version']!=report_version or target not in current['targets']:
                raise HTTPException(409,'Отчёт или расписание изменились')
            destination = schedules.config.destinations(user['tenant_id']).get(target['key'])
            if destination is None: raise HTTPException(403,'Получатель недоступен')
            schedules.send(schedules.config.secret_values().get('TELEGRAM_BOT_TOKEN',''),destination,current['text'])
            delivery.status = 'sent'
        except HTTPException:
            delivery.status='blocked'; delivery.error='AUTHORITY_CHANGED'
        except Exception:
            delivery.status='unknown'; delivery.error='DELIVERY_UNKNOWN'
        log(db,user,'reports.delivery_finished',{'delivery_id':delivery.id,'status':delivery.status,'error':delivery.error})
        db.commit()
    return deliveries(db,user,identity)


def chart_guidance(db, user, body):
    """Existing plan-fact and local events; no interpolation of missing sales."""
    import calendar
    from datetime import timedelta, datetime, time, timezone
    from zoneinfo import ZoneInfo
    from . import pnl, platform_core as core
    from ..mp_action_models import MPAction
    reports.authorize(user)
    core.authorize(user,'finance.read')
    metric = 'net_revenue' if body.metric=='revenue' else 'before_tax'
    today = now().astimezone(ZoneInfo('Europe/Moscow')).date()
    month = body.period.since.replace(day=1)
    plans = []
    while month <= body.period.until:
        total = next((t for t in pnl.planning_only(db,user,month.strftime('%Y-%m')) if t['key']==metric),{}) if body.provider=='all' else {}
        forecast = None
        reason = 'Прогноз доступен для текущего месяца по полным закрытым дням' if body.provider=='all' else 'План площадки отсутствует: общий план не распределяется'
        if month == today.replace(day=1) and today.day>1 and body.provider=='all' and body.metric=='revenue':
            period = type(body.period)(since=month,until=today-timedelta(days=1))
            result = reports.query(db,user,['revenue'],['day'],period=period,limit=1000)
            values = [r['metrics']['revenue'] for r in result['rows']]
            if len(values)==today.day-1 and all(v['complete'] for v in values):
                forecast = str((sum((Decimal(v['value']) for v in values),Decimal(0))/(today.day-1)*calendar.monthrange(month.year,month.month)[1]).quantize(Decimal('.01')))
                reason = 'Линейный прогноз по темпу закрытых дней; сезонность и будущие акции не учтены'
        if body.metric=='before_tax' and month == today.replace(day=1):
            # The approved management forecast already uses P&L line plans;
            # do not extrapolate known partial costs as if they were complete.
            forecast = total.get('forecast')
            reason = 'Прогноз P&L из план-факта; расходы и сезонность заданы планом'
        plans.append({'month':month.strftime('%Y-%m'),'plan':total.get('plan'),'forecast':forecast,'reason':reason})
        month = reports.shift_month(month,1)
    annotations=[]
    if 'mp_actions.read' in ai_jobs.permissions(user):
        start=datetime.combine(body.period.since,time.min,ZoneInfo('Europe/Moscow')).astimezone(timezone.utc)
        end=datetime.combine(body.period.until+timedelta(days=1),time.min,ZoneInfo('Europe/Moscow')).astimezone(timezone.utc)
        actions=db.scalars(select(MPAction).where(MPAction.tenant_id==user['tenant_id'],MPAction.status=='done',MPAction.finished_at>=start,MPAction.finished_at<end,
            MPAction.provider==body.provider if body.provider!='all' else True).order_by(MPAction.finished_at).limit(200))
        for action in actions:
            label={'price':'Изменение цены','promo_join':'Вход в акцию','promo_leave':'Выход из акции'}.get(action.kind)
            if label:
                at=action.finished_at
                if at.tzinfo is None:at=at.replace(tzinfo=timezone.utc)
                annotations.append({'day':at.astimezone(ZoneInfo('Europe/Moscow')).date(),'label':label})
    from ..marketplace_work_models import MarketplaceAccount, MarketplaceFact
    from ..report_models import BITS
    accounts = set(db.scalars(select(MarketplaceAccount.id).where(MarketplaceAccount.tenant_id==user['tenant_id'],
        MarketplaceAccount.provider.in_(['wb','ozon','ym']), MarketplaceAccount.provider==body.provider if body.provider!='all' else True)))
    coverage = {}
    for day,account,mask in db.execute(select(FactSKUDay.day,FactSKUDay.account_id,FactSKUDay.complete_mask).where(FactSKUDay.tenant_id==user['tenant_id'],
        FactSKUDay.grain=='provider',FactSKUDay.day>=body.period.since,FactSKUDay.day<=body.period.until,
        FactSKUDay.provider==body.provider if body.provider!='all' else True)):
        coverage.setdefault(day,{})[account]=bool(mask & BITS['revenue'])
    stocks = db.execute(select(MarketplaceFact.day,MarketplaceFact.account_id,MarketplaceFact.external_sku,func.sum(MarketplaceFact.quantity),func.count(MarketplaceFact.quantity),func.count()).where(
        MarketplaceFact.tenant_id==user['tenant_id'],MarketplaceFact.kind=='stocks',MarketplaceFact.account_id.in_(accounts),
        MarketplaceFact.day>=body.period.since,MarketplaceFact.day<=body.period.until).group_by(MarketplaceFact.day,MarketplaceFact.account_id,MarketplaceFact.external_sku))
    for day,account,sku,quantity,known,count in stocks:
        if quantity == 0 and known == count:
            annotations.append({'day':day,'label':'Нет в наличии · снимок остатков'})
    day=body.period.since
    while day<=min(body.period.until,today-timedelta(days=1)):
        loaded=coverage.get(day,{})
        if not loaded or not accounts.issubset(loaded) or not all(loaded.values()):
            annotations.append({'day':day,'label':'Пропуск синхронизации или неполный день'})
        day+=timedelta(days=1)
    return {'metric':body.metric,'plans':plans,'annotations':annotations[:300]}
