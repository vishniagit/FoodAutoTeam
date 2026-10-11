import re
from datetime import date,timezone
from fastapi import HTTPException
from sqlalchemy import select
from ..models import now
from ..workspace_models import IntegrationAccount,ImportBatch
from ..security import permissions

TEMPLATES={
    'local.catalog':{'system':'local','title':'Каталог: ручной CSV','financial':False,'import_prefix':'catalog:csv'},
    'local.finance':{'system':'local','title':'Финансы: ручной отчёт','financial':True,'import_prefix':'finance:'},
    'wb.cards':{'system':'wb','title':'WB: карточки','financial':False,'import_prefix':None},
    'wb.finance':{'system':'wb','title':'WB: финансовые отчёты','financial':True,'import_prefix':'finance:WB:'},
    'ozon.cards':{'system':'ozon','title':'Ozon: карточки','financial':False,'import_prefix':None},
    'ozon.finance':{'system':'ozon','title':'Ozon: финансовые отчёты','financial':True,'import_prefix':'finance:Ozon:'},
    'onec.catalog':{'system':'onec','title':'1С: каталог','financial':False,'import_prefix':None},
    'onec.finance':{'system':'onec','title':'1С: финансовые отчёты','financial':True,'import_prefix':'finance:1C:'},
}


def utc(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def access(user,template_key,write=False):
    if template_key not in TEMPLATES:raise HTTPException(404,'Тип потока не найден')
    if 'integrations.'+('write' if write else 'read') not in permissions(user):raise HTTPException(403)
    if TEMPLATES[template_key]['financial'] and 'finance.read' not in permissions(user):raise HTTPException(403,'Нет права читать финансовый поток')


def account(db,user,template_key,scope):
    expected=TEMPLATES[template_key]['system']
    if expected=='local':
        if scope!='local':raise HTTPException(422,'Локальный поток не связан с внешним кабинетом')
        return None
    row=db.scalar(select(IntegrationAccount).where(IntegrationAccount.id==scope,IntegrationAccount.tenant_id==user['tenant_id']))
    if not row:raise HTTPException(404,'Кабинет не найден')
    if row.system!=expected:raise HTTPException(422,'Кабинет относится к другой системе')
    return row


def validate_import_stream(template_key,stream,linked_account=None):
    prefix=TEMPLATES[template_key]['import_prefix']
    if stream is None:return
    if len(stream)>200 or any(ord(c)<32 for c in stream) or not prefix or not stream.startswith(prefix):
        raise HTTPException(422,'Нормализованный поток импорта не соответствует типу реестра')
    if template_key=='local.catalog' and stream!='catalog:csv':raise HTTPException(422,'Каталог импортируется через catalog:csv')
    if linked_account is not None and stream!=prefix+linked_account.name:
        raise HTTPException(422,'Имя кабинета в потоке импорта должно совпадать с зарегистрированным именем')


def clean_reference(value):
    value=value.strip()
    if len(value)<3 or re.search(r'(?i)(?:bearer\s+|-----BEGIN .*PRIVATE KEY|(?:access_token|api_key|password)\s*[:=]|eyJ[A-Za-z0-9_-]{10,}\.)',value):
        raise ValueError('Укажите основание без токенов, паролей и ключей')
    return value


def batch_meta(batch):
    logical=batch.payload.get('source_key',batch.source_key)
    return {'id':batch.id,'stream':batch.stream,'source_key':batch.source_key,'logical_source':logical,
        'revision':batch.revision,'payload_hash':batch.payload_hash,'row_count':batch.row_count,'updated_at':utc(batch.updated_at).isoformat()}


def linked_batch(db,user,stream,identity,lock=False):
    validate_import_stream(stream.template_key,stream.import_stream,account(db,user,stream.template_key,stream.account_scope))
    query=select(ImportBatch).where(ImportBatch.tenant_id==user['tenant_id'],ImportBatch.id==identity)
    if lock:query=query.with_for_update().execution_options(populate_existing=True)
    row=db.scalar(query)
    if not row:raise HTTPException(404,'Импорт не найден')
    if not stream.import_stream or row.stream!=stream.import_stream:raise HTTPException(422,'Импорт относится к другому потоку')
    return row


def require_period(batch,start,end,financial):
    if not financial:
        if start is not None or end is not None:raise HTTPException(422,'Ручной каталог не содержит датированного периода')
        return
    if start is None or end is None:raise HTTPException(422,'Для финансового отчёта нужен период')
    try:days=[date.fromisoformat(row['day']) for row in batch.payload.get('rows',[])]
    except (ValueError,KeyError,TypeError):raise HTTPException(422,'Даты исходного отчёта некорректны')
    if not days or min(days)>start or max(days)<end:raise HTTPException(422,'Исходный отчёт не покрывает границы запрошенного периода')


def verify_import(db,user,stream,request,identity):
    if stream.version!=request.stream_snapshot['version']:raise HTTPException(409,'Настройки потока изменились после запроса')
    batch=linked_batch(db,user,stream,identity,lock=True);meta=batch_meta(batch);baseline=request.batch_baseline
    require_period(batch,request.start,request.end,TEMPLATES[stream.template_key]['financial'])
    if meta['logical_source']!=baseline['logical_source'] or meta['payload_hash']==baseline['payload_hash'] or utc(batch.updated_at)<=utc(request.created_at):
        raise HTTPException(409,'Нужна новая загрузка того же источника после создания запроса')
    if batch.id==baseline['id'] and batch.revision<=baseline['revision']:raise HTTPException(409,'Ревизия импорта не увеличилась')
    if batch.id!=baseline['id'] and stream.template_key!='local.catalog':raise HTTPException(422,'Нужна новая ревизия исходного отчёта')
    return {**meta,'verified_by':user['id'],'verified_at':now().isoformat(),
        'verification':'normalized_import_changed','period_completeness':'date_boundaries_only' if request.start else 'not_date_based'}
