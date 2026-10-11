"""Pure manual weekly forecast quality evidence. No storage or scheduling.

Saved pre-week forecasts and rolling-origin backtests are different evidence
bases. Missing, censored or zero actuals never produce a fabricated good flag.
"""
from dataclasses import dataclass
from datetime import date,datetime,time,timedelta,timezone
from decimal import Decimal,localcontext
from hashlib import sha256
import json
import re
from typing import Iterable,Literal
from zoneinfo import ZoneInfo
from .scoped_forecast import Scope,validate_scope

ALGORITHM='weekly-forecast-quality-v1'
MAX_ROWS=1000
MAX_BYTES=2*1024*1024

@dataclass(frozen=True)
class Policy:
    version:int
    source_note:str
    enabled:bool=False
    threshold_pct:Decimal=Decimal('30')
    min_samples:int=5

@dataclass(frozen=True)
class Context:
    tenant_id:str
    sku_id:str
    scope:Scope
    timezone:str
    as_of:datetime

@dataclass(frozen=True)
class Prediction:
    day:date
    predicted:Decimal

@dataclass(frozen=True)
class Actual:
    day:date
    units:int
    known:bool=True
    censored:bool=False

@dataclass(frozen=True)
class SavedWeek:
    tenant_id:str
    sku_id:str
    scope:Scope
    timezone:str
    identity:str
    source_hash:str
    saved_at:datetime
    training_until_exclusive:date
    predictions:tuple[Prediction,...]
    source_current:bool=True
    source_complete:bool=True
    manual_adjustment:bool=False

@dataclass(frozen=True)
class ActualSource:
    tenant_id:str
    sku_id:str
    scope:Scope
    timezone:str
    source_hash:str
    rows:tuple[Actual,...]
    source_current:bool=True
    source_complete:bool=True

@dataclass(frozen=True)
class BacktestRow:
    day:date
    actual:int
    predicted:Decimal
    training_until_exclusive:date

@dataclass(frozen=True)
class SavedBacktest:
    tenant_id:str
    sku_id:str
    scope:Scope
    timezone:str
    identity:str
    source_hash:str
    saved_at:datetime
    basis:Literal['rolling_origin_prior_facts_only']
    rows:tuple[BacktestRow,...]
    source_current:bool=True
    source_complete:bool=True


def text(value:object,maximum:int=128)->str:
    if not isinstance(value,str) or not 1<=len(value)<=maximum or value!=value.strip() or any(ord(c)<32 or ord(c)==127 for c in value):raise ValueError('Invalid bounded source label')
    return value

def digest(value:object)->str:
    if not isinstance(value,str) or not re.fullmatch('[a-f0-9]{64}',value):raise ValueError('Invalid source fingerprint')
    return value

def day(value:object)->date:
    if type(value) is not date or not 2000<=value.year<=2100:raise ValueError('Unsupported business date')
    return value

def instant(value:object)->datetime:
    if not isinstance(value,datetime) or value.tzinfo is None or value.utcoffset() is None:raise ValueError('Aware source instant required')
    return value.astimezone(timezone.utc)

def decimal(value:object,places:int=6,maximum:Decimal=Decimal('1000000000000'))->Decimal:
    if type(value) is int:value=Decimal(value)
    elif isinstance(value,str):
        if len(value)>40 or not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',value):raise ValueError('Exact bounded decimal required')
        value=Decimal(value)
    if not isinstance(value,Decimal) or not value.is_finite() or value<0 or value>maximum or value.as_tuple().exponent < -places:raise ValueError('Exact bounded decimal required')
    return value

def exact(value:Decimal)->str:
    if value==0:return '0'
    rendered=format(value,'f')
    return rendered.rstrip('0').rstrip('.') if '.' in rendered else rendered

def boolean(value:object)->bool:
    if type(value) is not bool:raise ValueError('Explicit boolean required')
    return value

def count(value:object)->int:
    if type(value) is not int or not 0<=value<=1000000000000:raise ValueError('Invalid actual units')
    return value

def bounded(rows:Iterable)->tuple:
    result=[]
    for row in rows:
        if len(result)>=MAX_ROWS:raise ValueError('Quality source row cap exceeded')
        result.append(row)
    return tuple(result)

def scope_data(scope:Scope)->dict:
    validate_scope(scope)
    return {'channel':scope.channel,'manual_account_label':scope.manual_account_label}

def closed_week(context:Context)->tuple[date,date]:
    text(context.tenant_id);text(context.sku_id);scope_data(context.scope)
    if context.timezone not in ('UTC','Europe/Moscow'):raise ValueError('Unsupported business timezone')
    today=instant(context.as_of).astimezone(ZoneInfo(context.timezone)).date();day(today)
    end=today-timedelta(days=today.weekday()+1);start=end-timedelta(days=6);day(start);day(end)
    return start,end

def policy_data(policy:Policy)->dict:
    if type(policy.version) is not int or not 1<=policy.version<=2147483647 or type(policy.min_samples) is not int or not 1<=policy.min_samples<=7:raise ValueError('Invalid policy version or sample bound')
    source=text(policy.source_note,500)
    if len(source)<3:raise ValueError('Policy source required')
    return {'version':policy.version,'source_note':source,'enabled':boolean(policy.enabled),'threshold_pct':exact(decimal(policy.threshold_pct,4,Decimal('100000'))),'min_samples':policy.min_samples}

def source_scope(source,context:Context)->bool:
    text(source.tenant_id);text(source.sku_id);scope_data(source.scope);text(source.timezone,100)
    boolean(source.source_current);boolean(source.source_complete);digest(source.source_hash)
    if hasattr(source,'identity'):text(source.identity)
    if (source.tenant_id,source.sku_id)!=(context.tenant_id,context.sku_id):raise ValueError('Source ownership mismatch')
    return (source.tenant_id,source.sku_id,source.scope,source.timezone)==(context.tenant_id,context.sku_id,context.scope,context.timezone)

def canonical(value)->str:
    data=json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')
    if len(data)>MAX_BYTES:raise ValueError('Quality source byte cap exceeded')
    return sha256(data).hexdigest()

def result(context,policy,start,end,basis,pairs,source,reasons,missing,censored,manual=False):
    config=policy_data(policy);threshold=decimal(policy.threshold_pct,4,Decimal('100000'))
    errors=[];relative=[];zero=0
    with localcontext() as local:
        local.prec=50
        for actual,predicted in pairs:
            error=abs(predicted-Decimal(actual));errors.append(error)
            if actual:relative.append(error/Decimal(actual)*100)
            else:zero+=1
        mae=sum(errors,Decimal(0))/len(errors) if errors else None
        mape=sum(relative,Decimal(0))/len(relative) if relative else None
        if len(relative)<policy.min_samples:reasons.append('minimum_positive_actual_samples_not_met')
        if pairs and not relative:reasons.append('zero_actual_mape_undefined')
        if not pairs:reasons.append('no_comparable_observations')
        if missing:reasons.append('incomplete_week_coverage')
        if censored:reasons.append('censored_actual_sales_not_demand')
        reasons=sorted(set(reasons))
        eligible=not reasons and mape is not None
        exceeded=mape>threshold if eligible and policy.enabled else None
        state='disabled' if not policy.enabled else ('insufficient_data' if not eligible else ('backtest_evaluated' if basis=='saved_rolling_origin_backtest' else 'unreliable' if exceeded else 'within_threshold'))
        report={'algorithm':ALGORITHM,'basis':basis,'period':{'from':start.isoformat(),'until':end.isoformat(),'closed':True,'timezone':context.timezone},'scope':scope_data(context.scope),'policy':config,'state':state,'threshold_exceeded':exceeded,'weekly_unreliable':exceeded if basis=='saved_pre_week_forecast_vs_registered_actual' else None,'mape_pct':format(mape.quantize(Decimal('0.000001')),'f') if mape is not None else None,'mae_units':format(mae.quantize(Decimal('0.000001')),'f') if mae is not None else None,'sample_count':len(pairs),'mape_sample_count':len(relative),'zero_actual_count':zero,'missing_dates':missing,'censored_dates':censored,'reasons':reasons,'manual_adjustment':manual,'company_accepted':False,'accuracy_guaranteed':False,'external_writes':0,'automation_active':False,'source':source,'limitations':['Registered sales are not independently verified demand.','Backtest is not a saved pre-week prediction.','No platform inventory allocation or external coverage verification.']}
        report['evidence_hash']=canonical({'tenant_id':context.tenant_id,'sku_id':context.sku_id,**report})
        return report

def evaluate_week(context:Context,policy:Policy,forecast:SavedWeek|None,actual:ActualSource|None)->dict:
    start,end=closed_week(context);policy_data(policy);reasons=[];source={};predictions={};actuals={};manual=False
    if forecast is None:reasons.append('saved_pre_week_forecast_missing')
    else:
        if not source_scope(forecast,context):reasons.append('forecast_scope_mismatch')
        saved=instant(forecast.saved_at);cutoff=day(forecast.training_until_exclusive);manual=boolean(forecast.manual_adjustment)
        source['forecast']={'id':forecast.identity,'source_hash':forecast.source_hash,'saved_at':saved.isoformat(),'training_until_exclusive':cutoff.isoformat(),'current':forecast.source_current,'complete':forecast.source_complete}
        if saved>=datetime.combine(start,time.min,ZoneInfo(context.timezone)).astimezone(timezone.utc) or cutoff>start:reasons.append('forecast_not_frozen_before_week')
        if not forecast.source_current:reasons.append('forecast_source_not_current')
        if not forecast.source_complete:reasons.append('forecast_source_incomplete')
        all_predictions=[]
        for row in bounded(forecast.predictions):
            if not isinstance(row,Prediction):raise ValueError('Invalid prediction row')
            target=day(row.day);value=decimal(row.predicted)
            if target in predictions:raise ValueError('Duplicate prediction date')
            predictions[target]=value;all_predictions.append([target.isoformat(),exact(value)])
        source['forecast']['rows']=sorted(all_predictions)
    if actual is None:reasons.append('actual_source_missing')
    else:
        if not source_scope(actual,context):reasons.append('actual_scope_mismatch')
        source['actual']={'source_hash':actual.source_hash,'current':actual.source_current,'complete':actual.source_complete}
        if not actual.source_current:reasons.append('actual_source_not_current')
        if not actual.source_complete:reasons.append('actual_source_incomplete')
        all_actuals=[]
        for row in bounded(actual.rows):
            if not isinstance(row,Actual):raise ValueError('Invalid actual row')
            target=day(row.day);count(row.units);boolean(row.known);boolean(row.censored)
            if target in actuals:raise ValueError('Duplicate actual date')
            actuals[target]=row;all_actuals.append([target.isoformat(),row.units,row.known,row.censored])
        source['actual']['rows']=sorted(all_actuals)
    pairs=[];missing=[];censored=[]
    for offset in range(7):
        target=start+timedelta(days=offset);actual_row=actuals.get(target)
        if target not in predictions or actual_row is None or not actual_row.known:missing.append(target.isoformat())
        elif actual_row.censored:censored.append(target.isoformat())
        else:pairs.append((actual_row.units,predictions[target]))
    if reasons:pairs=[] # Incompatible/stale/future sources cannot supply metric values.
    if any('scope_mismatch' in reason for reason in reasons):source={}
    return result(context,policy,start,end,'saved_pre_week_forecast_vs_registered_actual',pairs,source,reasons,missing,censored,manual)

def evaluate_backtest(context:Context,policy:Policy,saved:SavedBacktest|None)->dict:
    start,end=closed_week(context);policy_data(policy);reasons=[];source={};pairs=[];dates=set()
    if saved is None:reasons.append('saved_backtest_missing')
    else:
        if not source_scope(saved,context):reasons.append('backtest_scope_mismatch')
        if saved.basis!='rolling_origin_prior_facts_only':raise ValueError('In-sample or unknown backtest basis is prohibited')
        saved_at=instant(saved.saved_at)
        if saved_at>instant(context.as_of):reasons.append('future_saved_backtest')
        if not saved.source_current:reasons.append('backtest_source_not_current')
        if not saved.source_complete:reasons.append('backtest_source_incomplete')
        rows=[]
        for row in bounded(saved.rows):
            if not isinstance(row,BacktestRow):raise ValueError('Invalid backtest row')
            target=day(row.day);cutoff=day(row.training_until_exclusive);value=decimal(row.predicted);count(row.actual)
            if target in dates:raise ValueError('Duplicate backtest target')
            dates.add(target)
            if cutoff>target:raise ValueError('Backtest includes future training facts')
            rows.append([target.isoformat(),row.actual,exact(value),cutoff.isoformat()])
            if start<=target<=end:pairs.append((row.actual,value))
        source={'id':saved.identity,'source_hash':saved.source_hash,'saved_at':saved_at.isoformat(),'basis':saved.basis,'rows':sorted(rows),'current':saved.source_current,'complete':saved.source_complete}
    if reasons:pairs=[]
    if 'backtest_scope_mismatch' in reasons:source={}
    missing=[(start+timedelta(days=offset)).isoformat() for offset in range(7) if start+timedelta(days=offset) not in dates]
    return result(context,policy,start,end,'saved_rolling_origin_backtest',pairs,source,reasons,missing,[])
