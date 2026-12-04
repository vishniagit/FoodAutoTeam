"""Semantic aggregates, completeness and tenant/role ACL. No external calls."""
from ..security import effective_roles
import calendar
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from fastapi import HTTPException
from sqlalchemy import Date, and_, case, cast, func, or_, select
from ..models import SKU, now
from ..report_models import FactSKUDay as Fact, FACT_METRICS, BITS, SavedReport
from ..report_schemas import Query
from ..security import permissions
from .audit import log

# key, Russian title, unit, direction, explanation. Derived values always
# divide aggregate inputs, never sum/average percentages from individual rows.
SPECS = [
 ('revenue','Выручка','₽',True,'Начисления площадок за вычетом возвратов; месячный источник money_v2.'),
 ('units','Продано','шт',True,'Проданные единицы площадки до возвратов, money_v2.sales.'),
 ('orders','Заказы','шт',True,'Уникальные WB srid / Ozon отправления, отменённые исключены. Только уровень площадки; без распределения по SKU.'),
 ('orders_units','Заказано единиц','шт',True,'Единицы из нормализованного потока заказов, отменённые исключены. Полнота закрытых дней как в today_metrics.orders.'),
 ('returns','Возвраты','шт',False,'Возвращённые единицы из оперативных продаж.'),
 ('returns_amount','Сумма возвратов','₽',False,'Возвраты из оперативных продаж.'),
 ('buyout_rate','Выкуп','%',True,'Нет данных без сопоставленной когорты заказов и выкупов.'),
 ('commission','Комиссия','₽',False,'Отдельная комиссия из финансового источника.'),
 ('logistics','Логистика','₽',False,'Расходы на логистику.'),
 ('storage','Хранение','₽',False,'Хранение и приёмка.'),
 ('acquiring','Эквайринг','₽',False,'Расходы на эквайринг.'),
 ('ads','Реклама','₽',False,'Реклама из начислений площадок, без банковского распределения.'),
 ('other_mp_costs','Другие расходы площадок','₽',False,'Другие услуги и знаковые компенсации.'),
 ('drr','ДРР','%',False,'Реклама / выручка × 100.'),
 ('cogs','Себестоимость','₽',False,'Датированная себестоимость и подтверждённые единицы упаковки money_v2.'),
 ('profit_known','Валовая прибыль','₽',True,'Известная прибыль после расходов площадки и себестоимости; до расходов компании.'),
 ('margin','Маржа','%',True,'Валовая прибыль / выручка × 100.'),
 ('average_price','Средняя цена','₽',True,'Оперативная выручка до возвратов / проданные единицы.'),
 ('revenue_operational','Выручка по продажам','₽',True,'Оперативные продажи за вычетом возвратов.'),
]
DERIVED = {'drr':('ads','revenue'), 'margin':('profit_known','revenue'),
           'average_price':('revenue_operational','returns_amount','units'), 'buyout_rate':('orders_units',)}
FORMULAS = {'drr':'SUM(ads) / SUM(revenue) * 100', 'margin':'SUM(profit_known) / SUM(revenue) * 100',
            'average_price':'(SUM(revenue_operational) + SUM(returns_amount)) / SUM(units)',
            'buyout_rate':'not_available: matched_order_cohort_required',
            'orders':'COUNT(DISTINCT marketplace_order_identity) at provider/day grain'}
FINANCIAL = set(FACT_METRICS)-{'units','orders','orders_units','returns','revenue_operational','returns_amount'} | {'drr','margin','average_price'}
DIMENSIONS = {'day':'Дата: день','week':'Дата: неделя','month':'Дата: месяц','provider':'Площадка',
              'sku':'SKU','category':'Категория','brand':'Бренд','sku_status':'Статус SKU','warehouse':'Склад'}


def authorize(user, write=False):
    if ('reports.write' if write else 'reports.read') not in permissions(user): raise HTTPException(403,'Недостаточно прав на отчёты')
    from .calculation_center import whole_workspace
    whole_workspace(user)


def money_allowed(user):
    return 'finance.read' in permissions(user)


def column_type(col, cols=()):
    from .ai_tables import ai_result_type, infer_report_type
    if col.type=='ai': return ai_result_type(col.config)
    if col.type=='formula': return infer_report_type(cols, col.config)
    if col.type=='lookup':
        if col.config.get('report_type'): return col.config['report_type']
        return 'money' if col.config.get('field') in ('cost','sales_30') else 'text'
    return col.type


def ai_columns(db,user,source,seen=None):
    from . import ai_tables as tables
    obj = tables.table(db,user,source[len('ai_table:'):])
    all_cols=tables.columns(db,obj)
    restricted = tables.restricted_columns(db,user,all_cols)
    seen=set(seen or ())
    if obj.id in seen or len(seen)>12: raise HTTPException(403,'Циклический источник отчёта')
    seen.add(obj.id)
    from .cash_ledger import can_payroll
    cols = []
    for col in all_cols:
        payroll = col.config.get('data_class') == 'payroll' or any(t in (col.key+' '+col.title).casefold() for t in ('payroll','salary','зарплат','оклад'))
        if payroll and not can_payroll(db,user): restricted.add(col.key)
        if (column_type(col,all_cols) in ('money','percent') or col.config.get('permission') == 'finance.read' or col.config.get('data_class')=='finance') and not money_allowed(user): restricted.add(col.key)
        if col.type=='lookup':
            linked=next((c for c in all_cols if c.key==col.config.get('link_column')),None)
            if linked and linked.config.get('target')=='row':
                try:
                    _,target_cols=ai_columns(db,user,'ai_table:'+linked.config.get('table_id',''),seen)
                    if col.config.get('field') not in {c.key for c in target_cols}: restricted.add(col.key)
                except HTTPException: restricted.add(col.key)
    for _ in all_cols:
        old=set(restricted)
        for col in all_cols:
            deps=set(re.findall(r'\{([a-zA-Z][a-zA-Z0-9_]*)\}',str(col.config.get('expression',''))+' '+str(col.config.get('prompt',''))))
            if col.type=='lookup': deps.add(col.config.get('link_column'))
            if deps & restricted: restricted.add(col.key)
        if old==restricted: break
    cols=[c for c in all_cols if c.key not in restricted]
    return obj,cols


def catalog(db,user,source='system'):
    authorize(user)
    if source.startswith('mp_analytics:'):
        from .marketplace_analytics import analytics_catalog
        return analytics_catalog(db, user, source)
    if source.startswith('ai_table:'):
        _,cols = ai_columns(db,user,source)
        return {'source':source,'metrics':[dict(key=c.key,name=c.title,formula='SUM',unit='₽' if column_type(c,cols)=='money' else '%' if column_type(c,cols)=='percent' else 'число',
            higher_is_better=None,description='Сумма заполненных ячеек; пропуски делают итог неполным.',source=source) for c in cols if column_type(c,cols) in ('number','money','percent')],
            'dimensions':[dict(key=c.key,name=c.title) for c in cols if column_type(c,cols) not in ('number','money','percent')]}
    if source != 'system': raise HTTPException(422,'Неизвестный источник')
    return {'source':source,'metrics':[dict(key=k,name=n,unit=u,higher_is_better=h,description=d,
        formula=FORMULAS.get(k,'SUM('+k+')'),source='money_v2')
        for k,n,u,h,d in SPECS if money_allowed(user) or k not in FINANCIAL],
        'dimensions':[dict(key=k,name=n,available=k!='warehouse',description='В текущем финансовом источнике склад не атрибутирован.' if k=='warehouse' else '') for k,n in DIMENSIONS.items()]}


def validate(db,user,body):
    cat = catalog(db,user,body.source)
    metrics = {m['key'] for m in cat['metrics']}; dims = {d['key'] for d in cat['dimensions']}
    if set(body.metrics)-metrics: raise HTTPException(403,'Метрика недоступна или неизвестна')
    if (set(body.dimensions)|set(body.filters))-dims: raise HTTPException(422,'Неизвестное или недоступное измерение')
    if body.source=='system' and any(value is not None and not isinstance(value,str) for values in body.filters.values() for value in values):
        raise HTTPException(422,'Значения системного фильтра: строка или null')
    if any(s.key not in set(body.metrics)|set(body.dimensions) for s in body.sort): raise HTTPException(422,'Сортировка только по выбранному полю')
    if body.source.startswith('ai_table:'):
        _,cols=ai_columns(db,user,body.source)
        if body.date_column and not any(c.key==body.date_column and c.type=='date' for c in cols): raise HTTPException(422,'Выберите доступную колонку даты')
        if body.compare and not body.date_column: raise HTTPException(422,'Для сравнения таблицы нужна колонка даты')
    return body


def shift_month(day, months):
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def whole_months(period):
    return period.since.day == 1 and period.until.day == calendar.monthrange(period.until.year, period.until.month)[1]


def previous_period(period,compare):
    if compare == 'previous_period':
        end=period.since-timedelta(days=1)
        if whole_months(period):
            months=(period.until.year-period.since.year)*12+period.until.month-period.since.month+1
            return type(period)(since=shift_month(period.since,-months),until=end)
        return type(period)(since=end-(period.until-period.since),until=end)
    if compare == 'previous_year':
        def shifted(d): return d.replace(year=d.year-1,day=min(d.day,calendar.monthrange(d.year-1,d.month)[1]))
        return type(period)(since=shifted(period.since),until=shifted(period.until))
    return None


def comparison_date(day, period, previous, compare=None):
    """Map a selected date back without duplicating the last day of a shorter month."""
    if whole_months(period) or compare=='previous_year':
        months=(previous.since.year-period.since.year)*12+previous.since.month-period.since.month
        result=shift_month(day,months)
        return result if result.day==day.day and previous.since<=result<=previous.until else None
    result=previous.since+(day-period.since)
    return result if previous.since<=result<=previous.until else None


def cell(value,complete,reason=None):
    return {'value':str(value) if value is not None and complete else None,'known_value':str(value) if value is not None else None,
            'complete':bool(complete and value is not None),'reason':None if complete and value is not None else reason or 'нет данных: источник неполон'}


def measure(raw,flags,metrics):
    output={}
    for metric in metrics:
        deps=DERIVED.get(metric,(metric,)); complete=all(flags.get(k,False) for k in deps)
        values=[raw.get(k) for k in deps]; value=values[0]
        if metric=='buyout_rate': value=None; complete=False
        elif metric in ('drr','margin'):
            value=values[0]*100/values[1] if all(v is not None for v in values) and values[1]>0 else None
        elif metric=='average_price': value=(values[0]+values[1])/values[2] if all(v is not None for v in values) and values[2]>0 else None
        if metric in DERIVED and value is not None: value=value.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        output[metric]=cell(value,complete,'нет данных: нет сопоставленной когорты выкупа' if metric=='buyout_rate' else None)
    return output


def expression(db,key):
    day=Fact.day
    if key=='day': return day
    if key=='week':
        if db.bind.dialect.name=='postgresql': return cast(func.date_trunc('week',day),Date)
        return func.date(day, '-6 days', 'weekday 1')
    if key=='month':
        return cast(func.date_trunc('month',day),Date) if db.bind.dialect.name=='postgresql' else func.date(day,'start of month')
    return {'provider':Fact.provider,'sku':Fact.sku_id,'category':SKU.category,'brand':SKU.brand,'sku_status':SKU.status,
            'warehouse':case((Fact.id.is_(None),None),else_=None)}[key]


def system_aggregate(db,user,body,period):
    deps=sorted({d for m in body.metrics for d in DERIVED.get(m,(m,))})
    base=[Fact.tenant_id==user['tenant_id'],Fact.day>=period.since,Fact.day<=period.until]
    conditions=list(base)
    for key,values in body.filters.items():
        if key in ('day','week','month'):
            try: values=[date.fromisoformat(v) if v is not None else None for v in values]
            except (ValueError,TypeError): raise HTTPException(422,'Фильтр даты требует ISO-дату') from None
        expr=expression(db,key); conditions.append(or_(expr.in_([v for v in values if v is not None]),expr.is_(None) if None in values else False))
    keys=set(body.dimensions)|set(body.filters)
    exprs=[expression(db,k) for k in body.dimensions]
    aggregates=[]
    for dep in deps:
        aggregates.extend([func.sum(getattr(Fact,dep)),func.min(case((Fact.complete_mask.op('&')(BITS[dep])!=0,1),else_=0))])
    source=Fact.__table__
    if keys & {'category','brand','sku_status'}:
        source=source.outerjoin(SKU.__table__,and_(SKU.id==Fact.sku_id,SKU.tenant_id==Fact.tenant_id))
    def statement(grouped):
        q=select(*(exprs if grouped else []),*aggregates).select_from(source).where(*conditions)
        return q.group_by(*exprs) if grouped and exprs else q
    totals=db.execute(statement(False)).one()
    records=list(db.execute(statement(True))) if exprs else [totals]
    # Daily provider rows encode coverage even when no offer had transactions.
    guards=list(db.execute(select(Fact.provider,Fact.account_id,func.count(func.distinct(Fact.day))).where(*base,Fact.grain=='provider').group_by(Fact.provider,Fact.account_id)))
    expected=(period.until-period.since).days+1
    selected=body.filters.get('provider')
    coverage=bool(guards) and all(n==expected for provider,account_id,n in guards if selected is None or provider in selected)
    if selected: coverage &= set(selected)<={p for p,_,_ in guards}
    from ..marketplace_work_models import MarketplaceAccount
    required=list(db.execute(select(MarketplaceAccount.provider,MarketplaceAccount.id).where(MarketplaceAccount.tenant_id==user['tenant_id'])))
    coverage &= all((p,a) in {(p,a) for p,a,_ in guards} for p,a in required if p in ('wb','ozon','ym') and (selected is None or p in selected))
    # Provider-only costs belong in an unfiltered grand total, but cannot be allocated to products.
    attribution=set()
    product_keys={'sku','category','brand','sku_status'}
    allocation_filtered=bool(body.filters.keys() & product_keys)
    allocation_grouped=bool(set(body.dimensions) & product_keys)
    if allocation_filtered or allocation_grouped:
        shared=db.execute(select(*[func.sum(func.abs(getattr(Fact,d))) for d in deps]).where(*base,Fact.grain=='provider',
            Fact.provider.in_(selected) if selected is not None else True)).one()
        attribution={d for d,v in zip(deps,shared) if v}
    def convert(record,dimensions,needs_allocation):
        offset=len(dimensions); raw={}; flags={}
        for i,dep in enumerate(deps):
            raw[dep]=record[offset+2*i]; flags[dep]=bool(record[offset+2*i+1]) and coverage and not (needs_allocation and dep in attribution)
        return {'dimensions':dict(zip(dimensions,[str(v.date() if hasattr(v,'hour') else v) if v is not None else None for v in record[:offset]])),
                'metrics':measure(raw,flags,body.metrics),'previous':None,'delta':None}
    rows=[convert(r,body.dimensions,allocation_filtered or allocation_grouped) for r in records] if exprs or any(totals[i] is not None for i in range(0,len(totals),2)) else []
    return rows,convert(totals,[],allocation_filtered)


def ai_report_rows(db,user,body,period):
    from . import ai_tables as tables
    obj,cols=ai_columns(db,user,body.source); kinds={c.key:column_type(c,cols) for c in cols}
    items=[]; cursor=None
    while True:
        page=tables.get_rows(db,user,obj,[],[],500,cursor,
            period.since if obj.source_kind=='system' else None,period.until if obj.source_kind=='system' else None)
        items.extend(page['items']); cursor=page.get('next_cursor')
        if not cursor: break
        if len(items)>12000: raise HTTPException(422,'Слишком большая таблица для отчёта')
    selected=[]
    for item in items:
        values=item['cells']
        if body.date_column:
            day=values.get(body.date_column)
            if day is None: continue
            try: day=date.fromisoformat(day)
            except (ValueError,TypeError): continue
            if not period.since<=day<=period.until: continue
        if any(values.get(k) not in v for k,v in body.filters.items()): continue
        selected.append(item)
    return obj,kinds,selected


def ai_aggregate(db,user,body,period):
    _,kinds,items=ai_report_rows(db,user,body,period)
    grouped=defaultdict(list); selected=[]
    for item in items:
        values=item['cells']
        selected.append(values)
        grouped[tuple(json.dumps(values.get(k),ensure_ascii=False,sort_keys=True) for k in body.dimensions)].append(values)
    def aggregate(values,dims):
        result={}
        for metric in body.metrics:
            numbers=[]
            for row in values:
                try:
                    n=Decimal(str(row.get(metric)))
                    if n.is_finite(): numbers.append(n/100 if kinds[metric]=='money' else n)
                except (InvalidOperation,TypeError): pass
            result[metric]=cell(sum(numbers,Decimal(0)) if numbers else None,bool(values) and len(numbers)==len(values))
        return {'dimensions':dims,'metrics':result,'previous':None,'delta':None}
    return [aggregate(rows,dict(zip(body.dimensions,[json.loads(v) for v in key]))) for key,rows in grouped.items()],aggregate(selected,{})


def query(db,user,metrics,dimensions=(),filters=None,period=None,compare=None,limit=100,sort=(),source='system',date_column=None,_marginals=True):
    body=validate(db,user,Query(metrics=metrics,dimensions=list(dimensions),filters=filters or {},period=period,
        compare=compare,limit=limit,sort=list(sort),source=source,date_column=date_column))
    previous=previous_period(body.period,body.compare)
    if source.startswith('mp_analytics:'):
        from .marketplace_analytics import analytics_aggregate
        aggregate = analytics_aggregate
    else:
        aggregate = system_aggregate if source == 'system' else ai_aggregate
    rows,totals=aggregate(db,user,body,body.period)
    if previous:
        before,before_total=aggregate(db,user,body,previous)
        def key(row,old=False):
            result=dict(row['dimensions'])
            if old:
                for k in ('day','week','month'):
                    if result.get(k):
                        day=date.fromisoformat(result[k][:10])
                        original_day=day.day
                        if compare=='previous_year': day=day.replace(year=day.year+1,day=min(day.day,calendar.monthrange(day.year+1,day.month)[1]))
                        elif k=='month' or whole_months(body.period):
                            months=(body.period.since.year-previous.since.year)*12+body.period.since.month-previous.since.month
                            day=shift_month(day,months)
                        else: day+=body.period.since-previous.since
                        if k=='day' and (compare=='previous_year' or whole_months(body.period)) and day.day!=original_day:
                            result[k]='unmatched:'+result[k]
                            continue
                        if k=='week': day-=timedelta(days=day.weekday())
                        if k=='month': day=day.replace(day=1)
                        result[k]=str(day)
            return json.dumps(result,sort_keys=True,ensure_ascii=False)
        lookup={key(row,True):row for row in before}
        def attach(row,old):
            row['previous']=old['metrics'] if old else {m:cell(None,False) for m in body.metrics}
            row['delta']={m:str(Decimal(row['metrics'][m]['value'])-Decimal(row['previous'][m]['value']))
                if row['metrics'][m]['value'] is not None and row['previous'][m]['value'] is not None else None for m in body.metrics}
            row['delta_percent']={m:str((Decimal(row['delta'][m])/abs(Decimal(row['previous'][m]['value']))*100).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
                if row['delta'][m] is not None and Decimal(row['previous'][m]['value']) != 0 else None for m in body.metrics}
        for row in rows: attach(row,lookup.get(key(row)))
        attach(totals,before_total)
    rows.sort(key=lambda r:json.dumps(r['dimensions'],sort_keys=True,ensure_ascii=False))
    for order in reversed(body.sort):
        def value(row):
            if order.key in row['metrics']:
                v=row['metrics'][order.key]['known_value']; return Decimal(v) if v is not None else None
            return str(row['dimensions'].get(order.key)) if row['dimensions'].get(order.key) is not None else None
        present=[r for r in rows if value(r) is not None]; missing=[r for r in rows if value(r) is None]
        present.sort(key=value,reverse=order.direction=='desc'); rows=present+missing
    notes=['Финансовые источники выбраны за календарный месяц. Штуки и возвраты — оперативные продажи.',
           'Категория, бренд и статус SKU — текущие значения справочника.'] if source=='system' else ['Числовые и денежные ячейки суммируются. Деньги переведены из копеек в рубли.']
    if source.startswith('mp_analytics:'):
        notes = ['Последний снимок площадки в выбранном периоде.']
    if source.startswith('ai_table:') and not body.date_column:
        notes.append('Таблица рассматривается как текущий снимок: колонка даты не выбрана, период не фильтрует строки.')
    if source=='system' and (set(body.dimensions)|set(body.filters)) & {'sku','category','brand','sku_status'}:
        notes.append('Общие значения площадки не распределены по товарам. Товарные итоги таких метрик помечены неполными.')
    if 'warehouse' in body.dimensions: notes.append('нет данных: финансовый источник не задаёт склад; распределение не выполнялось.')
    marginals={}
    if _marginals and len(body.dimensions)>1:
        for name, dimensions in (('rows',body.dimensions[:1]),('columns',body.dimensions[1:])):
            marginal=query(db,user,metrics,dimensions,body.filters,body.period,body.compare,1000,(),source,date_column,False)
            marginals[name]=marginal['rows']
    return {'marginals':marginals,'source':source,'period':body.period.model_dump(mode='json'),'previous_period':previous.model_dump(mode='json') if previous else None,
            'rows':rows[:limit],'totals':totals,'row_count':len(rows),'truncated':len(rows)>limit,'notes':notes}


def execute(db,user,body):
    result = query(db, user, **body.model_dump())
    source = result['source']
    sku_dimension = 'sku' if source == 'system' else 'sku_id' if source.startswith('mp_analytics:') else None
    result['sku_names'] = {}
    if sku_dimension in body.dimensions:
        from .product_names import catalog_names
        groups = [result['rows'], *result['marginals'].values()]
        result['sku_names'] = catalog_names(db, user['tenant_id'], (
            row['dimensions'].get(sku_dimension) for group in groups for row in group))
    return result


def can_access(obj,user,write=False):
    return obj.tenant_id==user['tenant_id'] and (obj.owner==user['id'] or 'admin' in effective_roles(user) or
        bool(effective_roles(user) & set(obj.acl.get('write',[]))) or (not write and bool(effective_roles(user) & set(obj.acl.get('read',[])))))


def document(db,user,model,identity,write=False,check_widgets=True):
    authorize(user,write)
    obj=db.scalar(select(model).where(model.tenant_id==user['tenant_id'],model.id==identity,model.deleted_at.is_(None)).with_for_update() if write else
        select(model).where(model.tenant_id==user['tenant_id'],model.id==identity,model.deleted_at.is_(None)))
    if obj is None: raise HTTPException(404,'Отчёт или дашборд не найден')
    if not can_access(obj,user,write): raise HTTPException(403,'Нет доступа к документу')
    if model is SavedReport: validate(db,user,Query.model_validate(obj.query))
    elif check_widgets:
        for widget in obj.widgets: document(db,user,SavedReport,widget['report_id'])
    return obj


def present(obj):
    fields='id name owner acl version '+('query kind' if isinstance(obj,SavedReport) else 'widgets')
    result={k:getattr(obj,k) for k in fields.split()}
    if isinstance(obj, SavedReport): result['updated_at'] = obj.updated_at
    if not isinstance(obj,SavedReport): result['period']=(getattr(obj,'settings',None) or {}).get('period')
    return result


def listing(db,user,model):
    authorize(user); items=[]
    for obj in db.scalars(select(model).where(model.tenant_id==user['tenant_id'],model.deleted_at.is_(None)).order_by(model.created_at.desc()).limit(1000)):
        if not can_access(obj,user): continue
        try: document(db,user,model,obj.id,check_widgets=model is SavedReport)
        except HTTPException as e:
            if e.status_code in (403,404): continue
            raise
        items.append(present(obj))
    return {'items':items}


def save(db,user,model,body,identity=None):
    authorize(user,True)
    values=body.model_dump(mode='json',exclude={'version'})
    settings=None
    if model is not SavedReport:
        period=values.pop('period',None)
        settings={'period':period} if period else {}
    if model is SavedReport: validate(db,user,body.query)
    else:
        for widget in body.widgets: document(db,user,SavedReport,widget.report_id)
    if identity:
        obj=document(db,user,model,identity,True,check_widgets=False)
        if obj.version!=body.version: raise HTTPException(409,'Документ изменился')
        for k,v in values.items(): setattr(obj,k,v)
        if settings is not None: obj.settings={**(obj.settings or {}),**settings} if settings else {k:v for k,v in (obj.settings or {}).items() if k!='period'}
        obj.version+=1; obj.updated_at=now()
    else:
        if settings is not None: values['settings']=settings
        obj=model(tenant_id=user['tenant_id'],owner=user['id'],**values); db.add(obj); db.flush()
    log(db,user,'reports.document_saved',{'id':obj.id,'type':model.__tablename__,'version':obj.version})
    db.flush(); return present(obj)


def remove(db,user,model,identity,version):
    obj=document(db,user,model,identity,True,check_widgets=False)
    if obj.version!=version: raise HTTPException(409,'Документ изменился')
    obj.deleted_at=now(); obj.version+=1
    log(db,user,'reports.document_deleted',{'id':obj.id,'type':model.__tablename__,'version':obj.version})
