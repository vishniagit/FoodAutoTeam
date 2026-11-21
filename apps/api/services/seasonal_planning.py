"""Bounded saved seasonal inputs, account coverage and exact procurement demand."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING
import json
from . import seasonal_forecast as model
from .operations import recommend_quantity, money

MAX_RAW_ROWS=50000
MAX_RAW_BYTES=2*1024*1024


def bound_source(raw):
    if len(raw)>MAX_RAW_ROWS:return [],'source_row_limit_exceeded'
    for row in raw:
        if len(row)!=5 or any(type(value) is not int or not 0<=value<=10000000 for value in row[3:]):return [],'invalid_source_values'
        if any(not isinstance(value,str) or not 1<=len(value)<=100 for value in row[:3]):return [],'invalid_source_values'
        try:day=date.fromisoformat(row[0])
        except ValueError:return [],'invalid_source_values'
        if not 2000<=day.year<=2100:return [],'invalid_source_values'
    if len(json.dumps(raw,ensure_ascii=False,separators=(',',':')).encode('utf-8'))>MAX_RAW_BYTES:return [],'source_bytes_limit_exceeded'
    return raw,None


def aggregate(raw,as_of,training_days=model.TRAINING_DAYS):
    groups=defaultdict(list);labels=set();identities=set()
    for day,channel,account,units,stock in raw:
        day=date.fromisoformat(day)
        if day>=as_of:continue
        key=(day,channel,account)
        if key in identities:raise ValueError('Duplicate frozen daily account source')
        identities.add(key);labels.add((channel,account));groups[day].append((channel,account,units,stock))
    observations=[];missing=0;oos=overlap=0;training_missing=training_oos=training_overlap=0
    training_start=as_of-timedelta(days=training_days)
    for day,items in sorted(groups.items()):
        complete={(row[0],row[1]) for row in items}==labels
        actual_oos=any(row[3]<=0 for row in items)
        if not complete:missing+=1
        oos+=int(actual_oos);overlap+=int(actual_oos and not complete)
        if day>=training_start:
            training_missing+=int(not complete);training_oos+=int(actual_oos);training_overlap+=int(actual_oos and not complete)
        units=sum(row[2] for row in items)
        if units>10000000:raise ValueError('Aggregated daily units exceed supported bound')
        observations.append(model.Observation(day,units,int(complete and all(row[3]>0 for row in items))))
    return observations,{'registered_labels_count':len(labels),'excluded_incomplete_account_dates':missing,'incomplete_account_dates':missing,
        'recorded_oos_dates':oos,'censored_dates':sum(row.stock==0 for row in observations),'censor_overlap_dates':overlap,
        'incomplete_account_training_dates':training_missing,'recorded_oos_training_dates':training_oos,'training_censor_overlap_dates':training_overlap,
        'coverage_all_accounts_verified':False,
        'label_basis':'manual_recorded_channel_account_union_before_cutoff_not_verified_external_cabinets'}


def rolling(raw,as_of,training_days=model.TRAINING_DAYS):
    targets=sorted({date.fromisoformat(row[0]) for row in raw if date.fromisoformat(row[0])<as_of})[-14:]
    rows=[];errors=[];relative=[];excluded=0
    for day in targets:
        prior=[row for row in raw if date.fromisoformat(row[0])<day]
        observations,coverage=aggregate(prior,day,training_days)
        labels={(row[1],row[2]) for row in prior}
        actual=[row for row in raw if row[0]==day.isoformat()]
        if not labels or {(row[1],row[2]) for row in actual}!=labels or any(row[4]<=0 for row in actual):
            excluded+=1;continue
        prediction=model.forecast(observations,day,training_days=training_days)
        if not prediction['reliable']:continue
        actual_units=sum(row[3] for row in actual)
        predicted=Decimal(prediction['daily_forecast'][0]['units']);error=abs(predicted-actual_units)
        errors.append(error)
        if actual_units>0:relative.append(error/actual_units*100)
        rows.append({'day':day.isoformat(),'actual':actual_units,'predicted':str(predicted),'profile_years':prediction['profile']['source_years'],
            'training_until_exclusive':day.isoformat(),'registered_labels_count':coverage['registered_labels_count']})
    return {'algorithm_version':model.ALGORITHM,'available':bool(errors),'sample_count':len(errors),'mape_sample_count':len(relative),
        'mae':str(money(sum(errors)/len(errors))) if errors else None,'mape_pct':str(money(sum(relative)/len(relative))) if relative else None,
        'mape_missing_reason':'zero_actual_demand' if errors and not relative else ('insufficient_training_or_account_coverage' if not errors else None),
        'rows':rows,'excluded_account_or_stockout_targets':excluded,'reason':'Скользящая проверка; набор записанных кабинетов и сезонность пересчитываются только по прошлым данным. Ручные поправки исключены.',
        'accuracy_guaranteed':False}


def manual_profile(values):
    if values is None:return None
    return model.ManualProfile(tuple(Decimal(value) for value in values['factors']),values['source'],values['version'],
        date.fromisoformat(values['effective_from']),date.fromisoformat(values['effective_until']))


def demand_basis(report,params):
    horizon=params['lead_days']+params['safety_days'] if params['safety_days'] is not None and params['lead_days'] is not None else None
    values=[Decimal(row['units']) for row in report['daily_forecast']]
    supported=horizon is not None and 0<horizon<=84
    demand=sum(values[:horizon],Decimal(0)) if supported else None
    half=Decimal(params['shelf_life_days'])/2 if params['shelf_life_days'] is not None else None
    shelf_days=min(Decimal(84),half) if half is not None else None
    shelf_demand=None
    if shelf_days is not None:
        whole=int(shelf_days)
        shelf_demand=sum(values[:whole],Decimal(0))+(values[whole]*(shelf_days-whole) if whole<84 else Decimal(0))
    return {'horizon_days':horizon,'horizon_supported':supported,'demand_units':str(demand) if demand is not None else None,
        'average_daily':str(demand/horizon) if demand is not None else None,'shelf_half_days':str(half) if half is not None else None,
        'shelf_forecast_days':str(shelf_days) if shelf_days is not None else None,'shelf_horizon_capped':bool(half and half>84),
        'shelf_demand_units':str(shelf_demand) if shelf_demand is not None else None,'basis':'exact_sum_of_daily_forecast'}


def compute(raw,source,as_of,scenario,params,stock,available,transit,consistent,supplier_blocked):
    training_days = params.get('training_days', model.TRAINING_DAYS)
    observations,coverage=aggregate(raw,as_of,training_days)
    report=model.forecast(observations,as_of,manual_profile(scenario.get('manual_monthly_profile')),training_days=training_days)
    report['training']['censored_training_dates']=report['training']['recorded_stockout_dates']
    report['training']['recorded_stockout_dates']=coverage['recorded_oos_training_dates']
    report['training']['incomplete_account_training_dates']=coverage['incomplete_account_training_dates']
    report['training']['censor_overlap_dates']=coverage['training_censor_overlap_dates']
    baseline=model.forecast(observations,as_of,training_days=training_days)
    manual=scenario.get('manual_daily') is not None
    daily=Decimal(scenario['manual_daily']) if manual else Decimal(report['daily'])
    basis=demand_basis(report,params)
    if manual:
        horizon=params['lead_days']+params['safety_days'] if params['safety_days'] is not None and params['lead_days'] is not None else None
        half=Decimal(params['shelf_life_days'])/2 if params['shelf_life_days'] is not None else None
        basis={**basis,'basis':'manual_flat_daily','horizon_supported':horizon is not None,'demand_units':str(daily*horizon) if horizon is not None else None,
            'average_daily':str(daily),'shelf_half_days':str(half) if half is not None else None,'shelf_forecast_days':str(half) if half is not None else None,
            'shelf_horizon_capped':False,'shelf_demand_units':str(daily*half) if half is not None else None}
    shelf_capacity=None
    if params['shelf_life_days'] is not None:
        shelf_capacity=max(Decimal(0),(daily*params['shelf_life_days']/2 if manual else Decimal(basis['shelf_demand_units']))-stock-transit)
    def blocked(code,reason):return {'quantity':0,'blocked':True,'reason':reason,'reason_code':code}
    if source.get('blocker'):recommendation=blocked(source['blocker'],'История превышает ограничение; частичный прогноз не используется')
    elif params.get('missing_parameters'):recommendation={**blocked('missing_procurement_parameters',params.get('conditions_reason') or 'Заполните подтверждённые параметры закупки SKU'),'quantity':None}
    elif params['shelf_life_days'] is None:recommendation=blocked('missing_product_policy','Заполните срок годности и страховой запас в настройках SKU')
    elif not consistent:recommendation=blocked('inconsistent_inventory','Партийный запас превышает физический: нужна сверка')
    elif not report['reliable']:recommendation=blocked('insufficient_training_coverage','Нужно не менее 14 наблюдаемых полных дней без дефицита')
    elif supplier_blocked:recommendation=blocked('supplier_blocked','Поставщик заблокирован')
    elif manual:
        recommendation=recommend_quantity(daily,available,transit,params['lead_days'],params['safety_days'],params['moq'],params['pack_size'],params['shelf_life_days'])
    elif not basis['horizon_supported']:recommendation=blocked('unsupported_forecast_horizon','Срок поставки и страховой запас превышают горизонт прогноза 84 дня')
    else:
        target=max(Decimal(0),Decimal(basis['demand_units'])-available-transit)
        quantity=int((max(target,Decimal(params['moq']))/params['pack_size']).to_integral_value(rounding=ROUND_CEILING))*params['pack_size'] if target>0 else 0
        recommendation={'quantity':quantity,'blocked':False,'reason':'Сумма прогноза по дням срока поставки и страхового запаса минус доступный запас и товары в пути' if quantity else 'Запас достаточен'}
    if not recommendation['blocked'] and recommendation['quantity']>10000000:
        recommendation=blocked('quantity_limit_exceeded','Рекомендованный заказ превышает поддерживаемое ограничение количества')
    if not recommendation['blocked'] and recommendation['quantity']>shelf_capacity:
        recommendation=blocked('physical_shelf_capacity_exceeded','Физический запас и MOQ превышают консервативный спрос до истечения срока годности')
    predicted={'daily':format(daily,'.6f'),'baseline_daily':baseline['daily'],'weeks':[format(daily*7,'.6f')]*12 if manual else report['weeks'],
        'reliable':report['reliable'],'observed_days':report['training']['observed_stocked_dates'],'manual':manual,
        'correction_reason':scenario['correction_reason'].strip(),'season':'1','seasonal_report':report,'procurement_basis':basis}
    return {'forecast':predicted,'recommendation':recommendation,'shelf_capacity':str(shelf_capacity) if shelf_capacity is not None else None,
        'backtest':rolling(raw,as_of,training_days),'history':[{'day':row.day.isoformat(),'units':row.units,'included':bool(row.stock)} for row in observations],
        'history_days':len(observations),'excluded_stockout_days':coverage['recorded_oos_dates'],'excluded_censored_days':coverage['censored_dates'],
        'seasonal_source':{**source,**coverage,'raw':raw}}
