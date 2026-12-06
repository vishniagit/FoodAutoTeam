"""Manual internal receipt allocation; no bank verification or ledger writes."""
from datetime import datetime,timezone,date
from zoneinfo import ZoneInfo
from decimal import Decimal,InvalidOperation
import hashlib,json
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select,update,String,LargeBinary,cast,func
from sqlalchemy.exc import IntegrityError
from ..payout_reconciliation_models import ExpectedPayout as Expected,BankReceipt as Receipt,PayoutReconciliationEvent as Event
from ..workspace_models import ImportBatch,SourceSnapshot
from ..security import permissions
from .pagination import utc
from .payout_reconciliation_tasks import prepare_exception_task

MAX_MINOR=999999999999999999
MAX_EVENTS=10000


def now():return datetime.now(timezone.utc)
def encoded(value):
    try:return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
    except (TypeError,ValueError,UnicodeError):raise HTTPException(422,'Некорректный источник сверки') from None
def digest(value):return hashlib.sha256(encoded(value)).hexdigest()
def money(minor):return format(Decimal(minor)/Decimal(100),'.2f')
def minor(value):
    try:amount=Decimal(str(value))
    except (InvalidOperation,ValueError):raise HTTPException(422,'Некорректная точная сумма') from None
    if not amount.is_finite() or not 0<=amount<=Decimal(MAX_MINOR)/100 or amount!=amount.quantize(Decimal('.01')):raise HTTPException(422,'Сумма должна быть конечной, неотрицательной и содержать не более двух десятичных знаков')
    return int(amount*100)


def owned(db,model,tenant,identity,lock=False):
    query=select(model).where(model.tenant_id==tenant,model.id==identity)
    if lock:query=query.with_for_update().execution_options(populate_existing=True)
    row=db.scalar(query)
    if row is None:raise HTTPException(404,'Источник сверки не найден')
    return row


def lease(db):
    if db.get_bind().dialect.name=='sqlite':db.execute(update(Expected).where(False).values(reconciliation_version=Expected.reconciliation_version))


def association(db,tenant,body,lock=False):
    value=body.get('import_association')
    if value is None:return None
    if not isinstance(value,dict) or set(value)!={'batch_id','revision','payload_hash'}:raise HTTPException(422,'Некорректная привязка финансового источника')
    query=select(ImportBatch.id,ImportBatch.stream,ImportBatch.revision,ImportBatch.payload_hash).where(ImportBatch.tenant_id==tenant,ImportBatch.id==value['batch_id'])
    if lock:query=query.with_for_update()
    row=db.execute(query).mappings().first()
    if row is None:raise HTTPException(404,'Финансовый источник не найден')
    if row['stream']!='finance:'+body['channel']+':'+body['account'] or row['revision']!=value['revision'] or row['payload_hash']!=value['payload_hash']:raise HTTPException(409,'Финансовый источник, ручная метка аккаунта или его редакция изменились')
    snapshot_id=db.scalar(select(SourceSnapshot.id).where(SourceSnapshot.tenant_id==tenant,SourceSnapshot.batch_id==row['id'],SourceSnapshot.revision==row['revision'],SourceSnapshot.payload_hash==row['payload_hash']).limit(1))
    if snapshot_id is None:raise HTTPException(409,'Нет зарегистрированного снимка указанной редакции источника')
    return {**value,'snapshot_id':snapshot_id,'basis':'registered_report_revision_association_not_payout_amount_derivation'}


def original(row):
    value={key:getattr(row,key) for key in ('reference','source_ref','source_transaction_id','source_note','channel','account')}
    value.update(amount=money(row.amount_minor),currency='RUB')
    if isinstance(row,Expected):value.update(expected_on=row.expected_on.isoformat(),import_association=row.import_association)
    else:value.update(received_on=row.received_on.isoformat(),bank_account_label=row.bank_account_label)
    return value


def valid(row):
    if type(row.amount_minor) is not int or not 1<=row.amount_minor<=MAX_MINOR or type(row.allocated_minor) is not int or not 0<=row.allocated_minor<=row.amount_minor or type(row.reconciliation_version) is not int or not 1<=row.reconciliation_version<=1000000000:return False
    return digest(original(row))==row.source_hash


def create(db,user,kind,body):
    if 'finance.write' not in permissions(user):raise HTTPException(403,'Нет доступа к записи финансовых источников')
    lease(db);model=Expected if kind=='expected' else Receipt
    payload={**body,'amount':money(minor(body['amount']))};fingerprint=digest(payload)
    previous=db.scalar(select(model).where(model.tenant_id==user['tenant_id'],model.idempotency_key==payload['idempotency_key']))
    if previous:
        if previous.request_hash!=fingerprint:raise HTTPException(409,'Ключ источника уже использован с другим содержимым')
        if not valid(previous):raise HTTPException(409,'Целостность исходной записи не подтверждена')
        return previous,True
    if kind=='receipt' and date.fromisoformat(payload['received_on'])>now().astimezone(ZoneInfo('Europe/Moscow')).date():raise HTTPException(422,'Дата зарегистрированного поступления не может быть в будущем по Москве')
    scope=(model.channel==payload['channel'],model.account==payload['account']) if kind=='expected' else (model.bank_account_label==payload['bank_account_label'],)
    duplicate=db.scalar(select(model.id).where(model.tenant_id==user['tenant_id'],model.source_transaction_id==payload['source_transaction_id'],*scope))
    if duplicate:raise HTTPException(409,'Такая строка источника уже зарегистрирована; откройте её, а не создавайте дубликат')
    fields={key:value for key,value in payload.items() if key not in {'amount','currency','import_association'}}
    fields['expected_on' if kind=='expected' else 'received_on']=date.fromisoformat(fields['expected_on' if kind=='expected' else 'received_on'])
    if kind=='expected':fields['import_association']=association(db,user['tenant_id'],payload,True)
    row=model(tenant_id=user['tenant_id'],created_at=now(),amount_minor=minor(payload['amount']),allocated_minor=0,reconciliation_version=1,
        last_action='none',source_hash='pending',request_hash=fingerprint,**fields)
    if kind=='expected':row.accepted_shortfall_minor=0
    row.source_hash=digest(original(row));db.add(row)
    try:db.flush()
    except IntegrityError:raise HTTPException(409,'Источник уже регистрируется; повторите исходный запрос с тем же ключом') from None
    return row,False


def state(row):
    if row.last_action=='exception':return 'mismatch'
    if row.allocated_minor==0:return 'unmatched'
    if row.allocated_minor==row.amount_minor:return 'matched'
    if isinstance(row,Expected) and row.accepted_shortfall_minor==row.amount_minor-row.allocated_minor:return 'shortfall_within_tolerance'
    return 'partial'


def present(row):
    if not valid(row):raise HTTPException(409,'Нарушена целостность зарегистрированного источника')
    value={**original(row),'id':row.id,'version':row.reconciliation_version,'allocated':money(row.allocated_minor),'remaining':money(row.amount_minor-row.allocated_minor),
        'source_hash':row.source_hash,'state':state(row),'created_at':utc(row.created_at).isoformat(),'bank_verified':False,'external_writes':0,
        'basis':'manually_registered_expected_payout' if isinstance(row,Expected) else 'manually_registered_bank_receipt'}
    if isinstance(row,Expected):value['accepted_shortfall']=money(row.accepted_shortfall_minor)
    return value


def source_pair(db,user,body,lock=False):
    expected=owned(db,Expected,user['tenant_id'],body['expected_id'],lock)
    receipt=owned(db,Receipt,user['tenant_id'],body['receipt_id'],lock)
    if not valid(expected) or not valid(receipt):raise HTTPException(409,'Нарушена целостность источника сверки')
    if expected.reconciliation_version!=body['expected_version'] or receipt.reconciliation_version!=body['receipt_version']:raise HTTPException(409,'Версия источника изменилась; обновите предпросмотр')
    return expected,receipt


def calculation(db,user,body,expected,receipt,lock=False,*,statement_group=False):
    blockers=[];linked_current=True
    if expected.import_association is not None:
        try:
            association(db,user['tenant_id'],{'channel':expected.channel,'account':expected.account,'import_association':{key:expected.import_association[key] for key in ('batch_id','revision','payload_hash')}},lock)
        except HTTPException as error:
            if error.status_code not in {404,409}:raise
            linked_current=False;blockers.append('linked_report_revision_changed')
    if receipt.channel is None:blockers.append('receipt_scope_unclassified')
    elif (expected.channel,expected.account)!=(receipt.channel,receipt.account):blockers.append('manual_account_scope_mismatch')
    offset=(receipt.received_on-expected.expected_on).days
    if abs(offset)>body['date_window_days']:blockers.append('date_outside_declared_window')
    if expected.reference!=receipt.reference and not (
            statement_group and receipt.channel == 'WB' and receipt.reference.startswith('bank-statement:')):
        blockers.append('payment_reference_mismatch')
    expected_remaining=expected.amount_minor-expected.allocated_minor;receipt_remaining=receipt.amount_minor-receipt.allocated_minor
    if expected_remaining==0:blockers.append('expected_already_fully_allocated')
    if receipt_remaining==0:blockers.append('receipt_already_fully_allocated')
    value={'expected':{key:present(expected)[key] for key in ('id','version','amount','allocated','remaining','reference','channel','account','expected_on','source_ref','source_transaction_id','source_hash')},
        'receipt':{key:present(receipt)[key] for key in ('id','version','amount','allocated','remaining','reference','channel','account','received_on','source_ref','source_transaction_id','bank_account_label','source_hash')},
        'date_window_days':body['date_window_days'],'date_offset_days':offset,'tolerance':money(minor(body['tolerance'])),
        'remaining_difference':money(receipt_remaining-expected_remaining),'maximum_allocation':money(min(expected_remaining,receipt_remaining)),
        'blockers':blockers,'can_allocate':not blockers,'linked_report_current':linked_current,'bank_verified':False,
        'bank_coverage_known':False,'external_writes':0,'basis':'explicit_manual_pair_not_automatic_bank_matching',
        'validation_date_basis':'Europe/Moscow_date_for_receipt_registration_not_verified_bank_value_date'}
    value['preview_hash']=digest(value)
    return value


def preview(db,user,body,*,statement_group=False):
    expected,receipt=source_pair(db,user,body)
    return calculation(db,user,body,expected,receipt,statement_group=statement_group)


def record(db,user,body,*,statement_group=False):
    if 'finance.write' not in permissions(user):raise HTTPException(403,'Нет доступа к записи сверки')
    lease(db)
    expected=owned(db,Expected,user['tenant_id'],body['expected_id'],True)
    receipt=owned(db,Receipt,user['tenant_id'],body['receipt_id'],True)
    request={**body,'tolerance':money(minor(body['tolerance'])),'allocation':money(minor(body['allocation']))};fingerprint=digest(request)
    previous_header=db.execute(select(Event.id,Event.request_hash).where(Event.tenant_id==user['tenant_id'],Event.idempotency_key==body['idempotency_key'])).first()
    if previous_header:
        if previous_header.request_hash!=fingerprint:raise HTTPException(409,'Ключ сверки уже использован с другим решением')
        serialized=cast(Event.snapshot,String)
        size=func.octet_length(serialized) if db.get_bind().dialect.name=='postgresql' else func.length(cast(serialized,LargeBinary))
        previous=db.scalar(select(Event).where(Event.tenant_id==user['tenant_id'],Event.id==previous_header.id,size<=16384))
        if previous is None or digest(previous.snapshot)!=previous.snapshot_hash:raise HTTPException(409,'Целостность исходного снимка сверки не подтверждена')
        return previous,True
    if max(expected.reconciliation_version,receipt.reconciliation_version)>=1000000000:raise HTTPException(422,'Достигнут предел версий сверки')
    source_pair(db,user,body,True)
    frozen=calculation(db,user,body,expected,receipt,True,statement_group=statement_group)
    if frozen['preview_hash']!=body['preview_hash']:raise HTTPException(409,'Предпросмотр сверки изменился; перечитайте текущие источники')
    allocation=minor(body['allocation']);tolerance=minor(body['tolerance']);shortfall=0
    if body['action']=='allocate':
        if not frozen['can_allocate'] or allocation<=0 or allocation>minor(frozen['maximum_allocation']):raise HTTPException(422,'Сумма или источники не допускают указанное распределение')
        residual=expected.amount_minor-expected.allocated_minor-allocation
        if body['accept_shortfall']:
            if not 0<residual<=tolerance:raise HTTPException(422,'Принять можно только явный ненулевой остаток в пределах указанного допуска')
            shortfall=residual
    elif allocation!=0 or body['accept_shortfall']:raise HTTPException(422,'Фиксация исключения не распределяет деньги и не принимает недоплату')
    next_expected=expected.reconciliation_version+1;next_receipt=receipt.reconciliation_version+1
    for model,row,values in ((Expected,expected,{'accepted_shortfall_minor':shortfall if body['action']=='allocate' else expected.accepted_shortfall_minor}),(Receipt,receipt,{})):
        result=db.execute(update(model).where(model.id==row.id,model.tenant_id==user['tenant_id'],model.reconciliation_version==row.reconciliation_version)
            .values(allocated_minor=row.allocated_minor+allocation,reconciliation_version=row.reconciliation_version+1,last_action=body['action'],**values),execution_options={'synchronize_session':False})
        if result.rowcount!=1:raise HTTPException(409,'Источники изменились во время записи сверки')
        db.refresh(row)
    event_id=str(uuid4())
    task=prepare_exception_task(db,user,event_id,body['action'],expected)
    snapshot={'preview':frozen,'action':body['action'],'allocation':money(allocation),'source_note':body['source_note'],
        'accepted_shortfall':money(shortfall),'expected_after':{'version':next_expected,'allocated':money(expected.allocated_minor),'remaining':money(expected.amount_minor-expected.allocated_minor),'state':state(expected)},
        'receipt_after':{'version':next_receipt,'allocated':money(receipt.allocated_minor),'remaining':money(receipt.amount_minor-receipt.allocated_minor),'state':state(receipt)},
        'task_created':task is not None,'task_id':task.id if task is not None else None,'bank_verified':False,'external_writes':0}
    if len(encoded(snapshot))>16384 or len(json.dumps(snapshot,ensure_ascii=True).encode())>16384:raise HTTPException(422,'Снимок сверки превышает 16 КиБ')
    row=Event(id=event_id,tenant_id=user['tenant_id'],expected_id=expected.id,receipt_id=receipt.id,expected_version=next_expected,receipt_version=next_receipt,
        action=body['action'],allocation_minor=allocation,actor_hash=digest({'tenant':user['tenant_id'],'subject':user['id']}),
        idempotency_key=body['idempotency_key'],request_hash=fingerprint,snapshot_hash=digest(snapshot),snapshot=snapshot,created_at=now())
    db.add(row);db.flush();return row,False


def event_metadata(row):
    return {key:getattr(row,key) for key in ('id','expected_id','receipt_id','expected_version','receipt_version','action','created_at','snapshot_hash')}|{'allocation':money(row.allocation_minor),'bank_verified':False,'external_writes':0}
