"""Bounded nonfinancial saved-v2 forecast and registered actual adapter.

Historical daily predictions must already exist in a saved scenario. No past
prediction is synthesized from current forecasts, weekly totals or scalar means.
"""
from datetime import date, datetime, time, timedelta, timezone
import json
from zoneinfo import ZoneInfo
from sqlalchemy import String, cast, func, select
from fastapi import HTTPException
from ..forecast_models import ForecastDecision
from ..workspace_models import SalesDay
from . import forecast_quality as pure
from .scoped_forecast import ALGORITHMS


def aware(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def saved_source(db,context,basis):
    start,end=pure.closed_week(context)
    query=select(ForecastDecision.id,ForecastDecision.created_at,
        func.length(cast(ForecastDecision.result_snapshot,String)).label('size')).where(
        ForecastDecision.tenant_id==context.tenant_id,ForecastDecision.sku_id==context.sku_id,
        ForecastDecision.algorithm_version.in_(tuple(ALGORITHMS.values())),ForecastDecision.created_at<=context.as_of)
    if basis=='weekly_forecast':query=query.where(ForecastDecision.created_at<datetime.combine(start,time.min,ZoneInfo(context.timezone)).astimezone(timezone.utc))
    scope=pure.scope_data(context.scope)
    for name,value in scope.items():
        expression=ForecastDecision.result_snapshot['demand_scope'][name].as_string()
        query=query.where(expression.is_(None) if value is None else expression==value)
    meta=db.execute(query.order_by(ForecastDecision.created_at.desc(),ForecastDecision.id.desc()).limit(1)).first()
    if meta is None:return None,{},set()
    if meta.size is None or meta.size>pure.MAX_BYTES:raise HTTPException(413,'Сохранённый источник превышает2MiB')
    saved=db.scalar(select(ForecastDecision.result_snapshot).where(ForecastDecision.tenant_id==context.tenant_id,ForecastDecision.id==meta.id))
    if len(json.dumps(saved,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8'))>pure.MAX_BYTES:
        raise HTTPException(413,'Сохранённый источник превышает2MiB UTF8')
    source=saved.get('scoped_source',{})
    if source.get('scope')!=scope or source.get('timezone')!=context.timezone:return None,{'reason':'saved_scope_or_timezone_mismatch'},set()
    cutoff=date.fromisoformat(source['as_of']);pure.day(cutoff)
    if cutoff>aware(meta.created_at).astimezone(ZoneInfo(context.timezone)).date():raise ValueError('Saved cutoff exceeds capture business date')
    raw=source.get('raw',[])
    if not isinstance(raw,list) or len(raw)>50000:raise HTTPException(413,'Сохранённый источник превышает предел')
    labels=set()
    for row in raw:
        if not isinstance(row,list) or len(row)!=5:raise ValueError('Invalid saved registered source')
        target=date.fromisoformat(row[0]);pure.day(target)
        if target>=cutoff:raise ValueError('Saved forecast source contains future facts')
        if context.scope.channel is not None and row[1]!=context.scope.channel:raise ValueError('Saved channel mismatch')
        if context.scope.manual_account_label is not None and row[2]!=context.scope.manual_account_label:raise ValueError('Saved account mismatch')
        pure.text(row[1]);pure.text(row[2]);pure.count(row[3]);pure.count(row[4])
        labels.add((row[1],row[2]))
    complete=source.get('blocker') is None
    if basis=='weekly_forecast':
        predictions=saved.get('forecast',{}).get('daily_forecast',[])
        if not isinstance(predictions,list) or len(predictions)>84:raise ValueError('Invalid saved daily horizon')
        rows=tuple(pure.Prediction(date.fromisoformat(row['day']),pure.decimal(row['units'])) for row in predictions)
        if any(not cutoff<=row.day<cutoff+timedelta(days=84) for row in rows):raise ValueError('Prediction outside saved future horizon')
        fingerprint=pure.canonical({'id':meta.id,'scope':scope,'timezone':context.timezone,'cutoff':cutoff.isoformat(),
            'rows':[[r.day.isoformat(),pure.exact(r.predicted)] for r in rows],'labels':sorted(labels),'complete':complete,
            'manual':saved.get('forecast',{}).get('manual',False),'saved_at':aware(meta.created_at).isoformat()})
        result=pure.SavedWeek(context.tenant_id,context.sku_id,context.scope,context.timezone,meta.id,fingerprint,
            aware(meta.created_at),cutoff,rows,source_complete=complete,manual_adjustment=saved.get('forecast',{}).get('manual',False))
    else:
        items=saved.get('backtest',{}).get('rows',[])
        if not isinstance(items,list) or len(items)>pure.MAX_ROWS:raise ValueError('Invalid saved backtest rows')
        rows=tuple(pure.BacktestRow(date.fromisoformat(row['day']),pure.count(row['actual']),pure.decimal(row['predicted']),
            date.fromisoformat(row['training_until_exclusive'])) for row in items)
        if any(row.day>=cutoff for row in rows):raise ValueError('Backtest actual target is not prior to saved source cutoff')
        fingerprint=pure.canonical({'id':meta.id,'scope':scope,'timezone':context.timezone,'complete':complete,
            'rows':[[r.day.isoformat(),r.actual,pure.exact(r.predicted),r.training_until_exclusive.isoformat()] for r in rows]})
        result=pure.SavedBacktest(context.tenant_id,context.sku_id,context.scope,context.timezone,meta.id,fingerprint,
            aware(meta.created_at),'rolling_origin_prior_facts_only',rows,source_complete=complete)
    return result,{'saved_forecast_id':meta.id,'source_hash':fingerprint,'registered_labels_count':len(labels)},labels


def actual_source(db,context,labels):
    start,end=pure.closed_week(context)
    query=select(SalesDay.day,SalesDay.channel,SalesDay.account,SalesDay.units,SalesDay.stock).where(
        SalesDay.tenant_id==context.tenant_id,SalesDay.sku_id==context.sku_id,SalesDay.day>=start,SalesDay.day<=end)
    if context.scope.channel is not None:query=query.where(SalesDay.channel==context.scope.channel)
    if context.scope.manual_account_label is not None:query=query.where(SalesDay.account==context.scope.manual_account_label)
    rows=db.execute(query.order_by(SalesDay.day,SalesDay.channel,SalesDay.account).limit(pure.MAX_ROWS+1)).all()
    if len(rows)>pure.MAX_ROWS:raise HTTPException(413,'Недельные факты превышают1000строк')
    labels=set(labels)|{(r.channel,r.account) for r in rows}
    if context.scope.manual_account_label is not None:labels={(context.scope.channel,context.scope.manual_account_label)}
    grouped={};raw=[]
    for row in rows:
        pure.text(row.channel);pure.text(row.account);pure.count(row.units);pure.count(row.stock)
        identity=(row.channel,row.account)
        daily=grouped.setdefault(row.day,{})
        if identity in daily:raise ValueError('Duplicate actual account/date')
        daily[identity]=row;raw.append([row.day.isoformat(),row.channel,row.account,row.units,row.stock])
    actual=[]
    for i in range(7):
        target=start+timedelta(days=i);items=grouped.get(target,{})
        known=bool(labels) and set(items)==labels
        actual.append(pure.Actual(target,sum(r.units for r in items.values()),known,any(r.stock==0 for r in items.values())))
    fingerprint=pure.canonical({'raw':raw,'expected_labels':sorted(labels),'scope':pure.scope_data(context.scope),'timezone':context.timezone})
    return pure.ActualSource(context.tenant_id,context.sku_id,context.scope,context.timezone,fingerprint,tuple(actual)),{
        'registered_rows':len(rows),'registered_labels_count':len(labels),'coverage_all_accounts_verified':False,
        'basis':'registered_manual_labels_union_not_authenticated_accounts','source_hash':fingerprint}
