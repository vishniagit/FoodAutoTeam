"""Unregistered v55 selected-source journal; never mutates FinanceLine/P&L."""
from datetime import datetime,timezone,date
from fastapi import HTTPException
from sqlalchemy import select,update,cast,func,String,LargeBinary
from sqlalchemy.exc import IntegrityError
from ..finance_mapping_models import FinanceMappingPolicy as Policy,FinanceMappingConfiguration as Configuration,FinanceMappingDecision as Decision
from ..workspace_models import ImportBatch,FinanceLine
from ..models import SKU
from ..security import permissions
from . import finance_mapping as calculation


def now():return datetime.now(timezone.utc)


def size(db,column):
    return func.octet_length(cast(column,String)) if db.get_bind().dialect.name=='postgresql' else func.length(cast(cast(column,String),LargeBinary))


def lease(db):
    if db.get_bind().dialect.name=='sqlite':db.execute(update(Policy).where(False).values(version=Policy.version))


def configuration_value(row):
    return {'channel':row.channel,'account':row.account,'rules':row.rules}


def valid_policy(row):
    try:calculation.rules(row.rules)
    except (ValueError,TypeError):return False
    return calculation.digest(configuration_value(row))==row.config_hash


def owned_policy(db,user,identity,version=None,lock=False):
    query=select(Policy).where(Policy.id==identity,Policy.tenant_id==user['tenant_id'],size(db,Policy.rules)<=65536)
    if lock:query=query.with_for_update().execution_options(populate_existing=True)
    row=db.scalar(query)
    if row is None:raise HTTPException(404,'Ручная политика не найдена или превышает предел')
    if not valid_policy(row):raise HTTPException(409,'Целостность ручной политики не подтверждена')
    if version is not None and row.version!=version:raise HTTPException(409,'Редакция ручной политики изменена')
    return row


def present_policy(row):
    return {'id':row.id,'channel':row.channel,'account':row.account,'version':row.version,'rules':row.rules,
        'source_note':row.source_note,'config_hash':row.config_hash,'updated_at':row.updated_at,
        'legacy_pnl_changed':False,'external_writes':0}


def replay(db,user,model,key,fingerprint,bound):
    head=db.execute(select(model.id,model.request_hash).where(model.tenant_id==user['tenant_id'],model.idempotency_key==key)).first()
    if head is None:return None
    if head.request_hash!=fingerprint:raise HTTPException(409,'UUID уже использован с другим содержимым')
    row=db.scalar(select(model).where(model.tenant_id==user['tenant_id'],model.id==head.id,size(db,model.snapshot)<=bound))
    if row is None or calculation.digest(row.snapshot)!=row.snapshot_hash:raise HTTPException(409,'Исходный снимок повреждён или превышает предел')
    return row


def bounded_snapshot(value,bound):
    if len(calculation.canonical(value))>bound or len(calculation.canonical_ascii(value))>bound:raise HTTPException(422,'Снимок финансовой интерпретации превышает предел')


def configure(db,user,body):
    if 'finance.write' not in permissions(user):raise HTTPException(403,'Нет права на ручную финансовую конфигурацию')
    lease(db);fingerprint=calculation.digest(body)
    old=replay(db,user,Configuration,body['idempotency_key'],fingerprint,65536)
    if old:return old,True
    query=select(Policy).where(Policy.tenant_id==user['tenant_id'],Policy.channel==body['channel'],Policy.account==body['account'],size(db,Policy.rules)<=65536).with_for_update().execution_options(populate_existing=True)
    row=db.scalar(query)
    if row:
        if not valid_policy(row) or row.version!=body['version']:raise HTTPException(409,'Редакция ручной политики изменилась')
        if row.version>=1000000000:raise HTTPException(422,'Исчерпаны редакции ручной политики')
    elif body['version']!=0:raise HTTPException(409,'Политика ещё не настроена: требуется явная версия 0')
    try:parsed=calculation.rules(body['rules'])
    except (ValueError,TypeError) as error:raise HTTPException(422,str(error)) from None
    selected=[parsed[key] for key in sorted(parsed)]
    value={'channel':body['channel'],'account':body['account'],'rules':selected};config_hash=calculation.digest(value)
    before=present_policy(row) if row else None
    at=now()
    if row:
        changed=db.execute(update(Policy).where(Policy.id==row.id,Policy.tenant_id==user['tenant_id'],Policy.version==body['version'])
            .values(version=row.version+1,rules=selected,source_note=body['source_note'],config_hash=config_hash,updated_at=at),execution_options={'synchronize_session':False})
        if changed.rowcount!=1:raise HTTPException(409,'Политика изменена параллельно')
        db.refresh(row)
    else:
        row=Policy(tenant_id=user['tenant_id'],channel=body['channel'],account=body['account'],version=1,rules=selected,source_note=body['source_note'],config_hash=config_hash,created_at=at,updated_at=at)
        db.add(row)
        try:db.flush()
        except IntegrityError:raise HTTPException(409,'Политика создаётся параллельно; повторите исходный UUID') from None
    after={**present_policy(row),'updated_at':row.updated_at.isoformat()}
    if before:before={**before,'updated_at':before['updated_at'].isoformat()}
    snapshot={'before':before,'after':after,'source_note':body['source_note'],'application':'journal_only_no_legacy_pnl_or_import_write'}
    bounded_snapshot(snapshot,65536)
    evidence=Configuration(tenant_id=user['tenant_id'],policy_id=row.id,policy_version=row.version,idempotency_key=body['idempotency_key'],
        request_hash=fingerprint,snapshot_hash=calculation.digest(snapshot),snapshot=snapshot,actor_hash=calculation.digest({'tenant':user['tenant_id'],'actor':user.get('id')}),created_at=at)
    db.add(evidence);db.flush();return evidence,False


def collect(db,user,policy,body,lock=False):
    start,end=date.fromisoformat(body['start']),date.fromisoformat(body['end'])
    if start>end or (end-start).days>365:raise HTTPException(422,'Нужен период до 366 дней')
    requested={item['id']:item for item in body['source_batches']}
    if len(requested)!=len(body['source_batches']) or not 1<=len(requested)<=20:raise HTTPException(422,'Выберите 1–20 разных редакций источников')
    batches=[]
    for identity in sorted(requested):
        query=select(ImportBatch.id,ImportBatch.stream,ImportBatch.revision,ImportBatch.payload_hash,ImportBatch.row_count).where(ImportBatch.tenant_id==user['tenant_id'],ImportBatch.id==identity)
        if lock:query=query.with_for_update()
        row=db.execute(query).mappings().first();expected=requested[identity]
        if row is None:raise HTTPException(404,'Выбранный финансовый источник не найден')
        if row['stream']!='finance:'+policy.channel+':'+policy.account or row['revision']!=expected['revision'] or row['payload_hash']!=expected['payload_hash']:raise HTTPException(409,'Редакция или ручная область финансового источника изменилась')
        batches.append({'id':identity,'revision':row['revision'],'payload_hash':row['payload_hash']})
    query=select(func.substr(FinanceLine.id,1,101).label('id'),func.substr(FinanceLine.batch_id,1,101).label('batch_id'),func.substr(FinanceLine.source_id,1,101).label('source_id'),
        func.substr(FinanceLine.sku_id,1,101).label('registered_sku_id'),func.substr(FinanceLine.article,1,81).label('article'),
        FinanceLine.amount,func.substr(FinanceLine.channel,1,11).label('channel'),func.substr(FinanceLine.account,1,121).label('account'),FinanceLine.day,
        func.substr(SKU.id,1,101).label('tenant_sku_id'),SKU.version.label('sku_version'))
    query=query.outerjoin(SKU,(SKU.id==FinanceLine.sku_id)&(SKU.tenant_id==FinanceLine.tenant_id)).where(FinanceLine.tenant_id==user['tenant_id'],FinanceLine.batch_id.in_(requested),
        FinanceLine.day>=start,FinanceLine.day<=end).order_by(FinanceLine.id).limit(calculation.MAX_ROWS+1)
    rows=db.execute(query).mappings().all();complete=len(rows)<=calculation.MAX_ROWS
    canonical=[]
    if complete:
        for row in rows:
            canonical.append({'id':row['id'],'source_id':row['source_id'],'batch_id':row['batch_id'],'article':row['article'],
                'amount':str(row['amount']),'channel':row['channel'],'account':row['account'],'day':row['day'].isoformat(),
                'sku_id':row['tenant_sku_id'],'sku_current':row['tenant_sku_id'] is not None,'sku_version':row['sku_version'],
                'registered_sku_reference_hash':calculation.digest({'id':row['registered_sku_id']})})
    invalid_scope=any(row['channel']!=policy.channel or row['account']!=policy.account for row in rows)
    source={'channel':policy.channel,'account':policy.account,'start':body['start'],'end':body['end'],'source_batches':batches,
        'registered_rows':len(rows) if complete else None,'scanned_at_least':len(rows),'complete_within_bounds':complete,'selected_source_coverage_not_all_account_reports':True}
    source_hash=calculation.digest({'source':source,'rows':canonical})
    result=calculation.calculate(canonical,policy.rules,source_complete=complete)
    if invalid_scope:result={'state':'insufficient_data','reason':'registered_line_scope_inconsistent','items':[],'unmatched':[],'totals':None,'source_rows_known':False,'legacy_pnl_changed':False}
    return source,source_hash,result


def preview(db,user,body,lock=False):
    policy=owned_policy(db,user,body['policy_id'],body['policy_version'],lock)
    source,source_hash,result=collect(db,user,policy,body,lock)
    value={'policy_id':policy.id,'policy_version':policy.version,'config_hash':policy.config_hash,'source':source,'source_hash':source_hash,
        'result':result,'source_basis':'registered_finance_lines_manual_article_mapping_not_external_operation_authentication',
        'legacy_pnl_changed':False,'external_writes':0}
    value['preview_hash']=calculation.digest(value)
    bounded_snapshot(value,2097152)
    return value


def capture(db,user,body):
    if 'finance.write' not in permissions(user):raise HTTPException(403,'Нет права сохранить финансовую интерпретацию')
    lease(db);fingerprint=calculation.digest(body)
    previous=replay(db,user,Decision,body['idempotency_key'],fingerprint,2097152)
    if previous:return previous,True
    request={key:body[key] for key in ('policy_id','policy_version','start','end','source_batches')}
    value=preview(db,user,request,True)
    if value['source_hash']!=body['source_hash'] or value['preview_hash']!=body['preview_hash']:raise HTTPException(409,'Источник или финансовый предпросмотр изменился')
    snapshot={**value,'source_note':body['source_note'],'captured_at':now().isoformat()}
    bounded_snapshot(snapshot,2097152)
    evidence=Decision(tenant_id=user['tenant_id'],policy_id=body['policy_id'],policy_version=body['policy_version'],source_hash=value['source_hash'],preview_hash=value['preview_hash'],
        idempotency_key=body['idempotency_key'],request_hash=fingerprint,snapshot_hash=calculation.digest(snapshot),snapshot=snapshot,
        actor_hash=calculation.digest({'tenant':user['tenant_id'],'actor':user.get('id')}),created_at=now())
    db.add(evidence);db.flush();return evidence,False


def metadata(row):
    return {key:getattr(row,key) for key in ('id','policy_id','policy_version','snapshot_hash','created_at')}|{'legacy_pnl_changed':False,'external_writes':0}
