"""Consistent bounded structural observations; no row-lock graph or scheduler.

Fresh transaction per operation: PostgreSQL REPEATABLE READ, SQLite explicit
BEGIN (preview/history) or BEGIN IMMEDIATE (capture). No global engine setting.
A point describes the transaction snapshot, not guaranteed latest-at-commit data.
"""
from contextlib import contextmanager
import hashlib
import json
from datetime import date, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session
from ..models import SKU, Task, now
from ..calendar_models import BusinessCalendar
from ..workspace_models import ProductLink, ProductPolicy
from ..defect_models import DataDefect
from ..catalog_quality_models import CatalogQualitySnapshot
from ..security import permissions, ROLES
from .audit import log
from .pagination import utc
from . import catalog_quality_history as pure

CAPS={'skus':5000,'links':50000,'policies':5000,'imports':10000}
OWNERS=(('onec','finance'),('wb','marketplace_manager'),('ozon','marketplace_manager'),('ym','marketplace_manager'))
CHANNELS={'WB':'wb','Ozon':'ozon','Яндекс Маркет':'ym'}


def allowed(user, permission):
    if permission not in permissions(user): raise HTTPException(403,'Недостаточно прав')


def finish_auth_reads(db):
    # actor/require currently only read sessions and employee activation. Never
    # discard an unexpected pending mutation when switching transaction owners.
    if db.new or db.dirty or db.deleted:
        raise HTTPException(409,'Завершите текущие изменения перед снимком качества')
    db.rollback()


@contextmanager
def snapshot(engine, *, write=False):
    with engine.connect() as base:
        connection=base.execution_options(isolation_level='REPEATABLE READ') if base.dialect.name=='postgresql' else base
        if connection.dialect.name=='sqlite':
            connection.exec_driver_sql('BEGIN IMMEDIATE' if write else 'BEGIN')
            transaction=connection.get_transaction()
        else:
            transaction=connection.begin()
            if not write: connection.exec_driver_sql('SET TRANSACTION READ ONLY')
        with Session(bind=connection,expire_on_commit=False) as db:
            try:
                yield db
                if write: db.flush()
                transaction.commit()
            except BaseException:
                if transaction.is_active: transaction.rollback()
                raise


def clock(db, tenant, at):
    row=db.execute(select(BusinessCalendar.timezone).where(BusinessCalendar.tenant_id==tenant)).first()
    zone=row.timezone if row else 'Europe/Moscow'
    try: business_date=at.astimezone(ZoneInfo(zone)).date()
    except ZoneInfoNotFoundError: raise HTTPException(422,'Проверьте часовой пояс рабочего календаря') from None
    return zone,business_date


def collect(db, user):
    from .import_defects import KINDS
    allowed(user,'quality.read')
    at=utc(now());tenant=user['tenant_id'];zone,business_date=clock(db,tenant,at)
    skus=db.execute(select(SKU.id,SKU.status,SKU.channels).where(SKU.tenant_id==tenant,SKU.status!='archived').order_by(SKU.id).limit(CAPS['skus']+1)).all()
    sku_ids=[row.id for row in skus[:CAPS['skus']]]
    links=db.execute(select(ProductLink.sku_id,ProductLink.system).where(ProductLink.tenant_id==tenant,ProductLink.sku_id.in_(sku_ids),ProductLink.status=='confirmed').order_by(ProductLink.id).limit(CAPS['links']+1)).all() if sku_ids else []
    policies=db.execute(select(ProductPolicy.sku_id,ProductPolicy.is_marked,ProductPolicy.is_vet_controlled).where(ProductPolicy.tenant_id==tenant,ProductPolicy.sku_id.in_(sku_ids)).order_by(ProductPolicy.sku_id).limit(CAPS['policies']+1)).all() if sku_ids else []
    defects=db.execute(select(DataDefect.id,DataDefect.status,DataDefect.kind,func.coalesce(Task.role,DataDefect.owner_role).label('owner_role'))
        .outerjoin(Task,(Task.id==DataDefect.task_id)&(Task.tenant_id==tenant)).where(DataDefect.tenant_id==tenant)
        .order_by(DataDefect.id).limit(CAPS['imports']+1)).all()
    reasons=[]
    for key,rows in (('skus',skus),('links',links),('policies',policies),('imports',defects)):
        if len(rows)>CAPS[key]:reasons.append(key+'_source_limit_exceeded')
    basis=pure.Basis('tenant_non_archived_catalog_and_import_queue','business_timezone_monday_week',zone,OWNERS,'product_manager')
    structural=[];imports=[]
    if not reasons:
        confirmed={};flags={row.sku_id:row for row in policies}
        for row in links:confirmed.setdefault(row.sku_id,set()).add(row.system)
        try:
            for row in skus:
                if not isinstance(row.channels,list) or any(channel not in CHANNELS for channel in row.channels):
                    raise ValueError('Unsupported channels')
                channels=tuple(sorted({CHANNELS[channel] for channel in row.channels}))
                policy=flags.get(row.id)
                structural.append(pure.StructuralSKU(row.id,row.status,channels,tuple(sorted({'onec',*channels})),
                    tuple(sorted(confirmed.get(row.id,set()))),policy.is_marked if policy else None,policy.is_vet_controlled if policy else None))
            for row in defects:
                if row.owner_role not in ROLES or row.kind not in KINDS:raise ValueError('Unsupported import classification')
                imports.append(pure.ImportDefect(row.id,row.status,row.kind,row.owner_role))
        except ValueError:
            reasons.append('invalid_structural_source');structural=[];imports=[]
    complete=not bool(reasons)
    point=pure.capture(tuple(structural),tuple(imports),basis,captured_at=at,business_date=business_date,source_complete=complete)
    # Pure returns unknown values on incomplete sources. Include exact bounded
    # diagnostic counts in its hash, so different cap observations are not merged.
    value=point.primitive()
    summary={'sku_rows_scanned':len(skus),'confirmed_link_rows_scanned':len(links),'policy_rows_scanned':len(policies),
        'import_rows_scanned':len(defects),'source_complete':complete,'source_caps':dict(CAPS),'reasons':reasons,
        'consistency':'one_database_transaction_snapshot_not_latest_at_commit',
        'link_completeness_basis':'confirmed_system_presence_not_per_cabinet_coverage',
        'import_owner_basis':'tenant_linked_task_role_else_stored_defect_owner'}
    if not complete:
        value['source_hash']=hashlib.sha256(json.dumps({'pure_hash':value['source_hash'],'diagnostics':summary},sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'point':value,'source_summary':summary,'read_only':True,'manual_only':True}


def represent(row):
    return {'id':row.id,'point':row.point,'source_summary':row.source_summary,'immutable':True,'manual_only':True}


def preview(engine,user):
    with snapshot(engine) as db:return collect(db,user)


def _capture(db,user,body):
    value=collect(db,user);point=value['point']
    if point['business_date']!=body.business_date.isoformat() or point['source_hash']!=body.expected_source_hash:
        raise HTTPException(409,'Дата или источники качества изменились; обновите предпросмотр')
    query=select(CatalogQualitySnapshot).where(CatalogQualitySnapshot.tenant_id==user['tenant_id'],
        CatalogQualitySnapshot.business_date==body.business_date,CatalogQualitySnapshot.algorithm==point['algorithm'],CatalogQualitySnapshot.source_hash==point['source_hash'])
    existing=db.scalar(query)
    if existing:return {**represent(existing),'unchanged':True}
    row=CatalogQualitySnapshot(id=str(uuid4()),tenant_id=user['tenant_id'],business_date=body.business_date,week_start=date.fromisoformat(point['week_start']),
        timezone=point['basis']['timezone'],source_hash=point['source_hash'],cohort_hash=point['cohort_hash'],algorithm=point['algorithm'],state=point['state'],
        point=point,source_summary=value['source_summary'],actor=user['id'],created_at=datetime.fromisoformat(point['captured_at']))
    db.add(row);db.flush();log(db,user,'catalog_quality.captured',{'id':row.id,'state':row.state,'business_date':row.business_date.isoformat()})
    # Midnight makes an expected-day request stale even within a coherent MVCC view.
    zone,today=clock(db,user['tenant_id'],utc(now()))
    if zone!=row.timezone or today!=row.business_date:raise HTTPException(409,'Начался новый рабочий день; обновите предпросмотр')
    return {**represent(row),'unchanged':False}


def capture(engine,user,body):
    allowed(user,'catalog.write');allowed(user,'quality.read')
    try:
        with snapshot(engine,write=True) as db:return _capture(db,user,body)
    except IntegrityError:
        # One bounded read-only replay after a simultaneous identical INSERT.
        with snapshot(engine) as db:
            point=collect(db,user)['point']
            if point['business_date']!=body.business_date.isoformat() or point['source_hash']!=body.expected_source_hash:
                raise HTTPException(409,'Источники изменились; обновите предпросмотр') from None
            row=db.scalar(select(CatalogQualitySnapshot).where(CatalogQualitySnapshot.tenant_id==user['tenant_id'],CatalogQualitySnapshot.business_date==body.business_date,
                CatalogQualitySnapshot.algorithm==point['algorithm'],CatalogQualitySnapshot.source_hash==body.expected_source_hash))
            if row:return {**represent(row),'unchanged':True}
        raise HTTPException(409,'Снимок сохраняется параллельно; повторите прежний запрос') from None
    except DBAPIError as error:
        code=getattr(error.orig,'sqlstate',None) or getattr(error.orig,'pgcode',None)
        if code in ('40001','40P01'):raise HTTPException(409,'Источники изменялись параллельно; обновите предпросмотр') from None
        raise


def restore_point(value):
    basis=value['basis']
    return pure.QualityPoint(datetime.fromisoformat(value['captured_at']),date.fromisoformat(value['business_date']),date.fromisoformat(value['week_start']),
        pure.Basis(basis['scope'],basis['calendar_basis'],basis['timezone'],tuple(tuple(pair) for pair in basis['link_owner_roles']),basis['compliance_owner_role']),
        value['source_hash'],value['cohort_hash'],value['state'],tuple(value['reasons']),value['sku_total'],value['sku_complete'],value['complete_pct'],
        tuple((row['kind'],row['system'],row['owner_role'],row['count']) for row in value['sku_defects']),value['import_total'],
        tuple((row['state'],row['kind'],row['owner_role'],row['count']) for row in value['import_defects']),algorithm=value['algorithm'])


def weeks(db,user,count):
    allowed(user,'quality.read');at=utc(now());zone,today=clock(db,user['tenant_id'],at)
    current=today-timedelta(days=today.weekday());start=current-timedelta(weeks=count)
    model=CatalogQualitySnapshot
    ranked=select(model.id,func.row_number().over(partition_by=model.week_start,order_by=(model.created_at.desc(),model.id.desc())).label('position'))
    ranked=ranked.where(model.tenant_id==user['tenant_id'],model.week_start>=start,model.week_start<=current,model.created_at<=at).subquery()
    rows=db.scalars(select(model).join(ranked,ranked.c.id==model.id).where(ranked.c.position==1).order_by(model.week_start).limit(count+1)).all()
    points=tuple(restore_point(row.point) for row in rows)
    result=pure.compare_weeks(tuple(point for point in points if point.basis.timezone==zone),as_of=at,timezone_name=zone,weeks=count)
    by_week={point.week_start.isoformat():point for point in points}
    for row in result['weeks']:
        current_point=by_week.get(row['week_start']);previous=by_week.get((date.fromisoformat(row['week_start'])-timedelta(weeks=1)).isoformat())
        if (current_point and current_point.basis.timezone!=zone) or (previous and previous.basis.timezone!=zone):
            row['completeness_delta_percentage_points']=None;row['comparison_missing_reason']='incompatible_basis_or_cohort'
        if current_point and current_point.basis.timezone!=zone:row['point']=current_point.primitive()
    return {**result,'manual_only':True,'history_points_read':len(rows),'timezone_basis':'current_team_calendar_no_user_override'}
