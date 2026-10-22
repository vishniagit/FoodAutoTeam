"""Explicit full-report import. An individual report is not whole-account coverage."""
import csv
import hashlib
import io
import json
import re
from datetime import date
from decimal import Decimal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from ..models import now
from ..attachment_models import Attachment
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceJob as Job, MarketplacePage as Page
from ..connectors.http import ResponseError
from .audit import log
from .marketplace_work import digest, save_fact
from .marketplace_reports import today
from .wb_finance_math import MONEY_FIELDS, amount, split

MAX_BYTES=8*1024*1024
MAX_ROWS=100000
IDENTITY=re.compile(r'[1-9][0-9]{0,19}')
REQUIRED=('rrdId','rrDate','nmId','sellerOperName','docTypeName','quantity',*MONEY_FIELDS,
          'installmentCofinancingAmount','paymentSchedule')


class Manifest(BaseModel):
    model_config=ConfigDict(extra='forbid', str_strip_whitespace=True)
    account_id:str=Field(min_length=1,max_length=64)
    report_id:str=Field(pattern=r'^[1-9][0-9]{0,19}$')
    since:date
    until:date
    currency:str=Field(pattern=r'^[A-Z]{3}$')
    report_type:int=Field(ge=1,le=2,strict=True)
    expected_rows:int=Field(ge=1,le=MAX_ROWS,strict=True)
    expected_payout:Decimal=Field(max_digits=18,decimal_places=2)
    source_ref:str=Field(min_length=8,max_length=500)
    full_report_confirmed:bool=Field(strict=True)


def fail(message):
    raise HTTPException(422, message)


def parse(content, filename):
    if not content or len(content)>MAX_BYTES: fail('Нужен файл до 8 МБ.')
    if filename.lower().endswith('.xlsx'):
        from .onec_stock import xlsx_rows, StockError
        try: cells=xlsx_rows(content,max_rows=MAX_ROWS+1,preserve_columns=True,reject_formulas=True)
        except StockError as error: fail(str(error))
        if not cells: fail('Файл пуст.')
        header=[str(value or '').strip() for value in cells[0]]
        if len(header)!=len(set(header)): fail('Повторяются названия столбцов.')
        return [dict(zip(header, values+[None]*(len(header)-len(values)))) for values in cells[1:] if any(value not in (None,'') for value in values)]
    try: text=content.decode('utf-8-sig')
    except UnicodeDecodeError: fail('Используйте UTF-8 CSV/JSON или XLSX.')
    if filename.lower().endswith('.json'):
        try: rows=json.loads(text)
        except (ValueError,RecursionError): fail('Повреждённый JSON.')
        if not isinstance(rows,list): fail('В JSON нужен массив строк детализации WB.')
        return rows
    try:
        reader=csv.DictReader(io.StringIO(text),delimiter=';' if text.partition('\n')[0].count(';')>=text.partition('\n')[0].count(',') else ',')
        if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames): fail('Нужны уникальные заголовки столбцов.')
        rows=[]
        for row in reader:
            if None in row: fail('Строка CSV не совпадает с заголовком.')
            rows.append(row)
            if len(rows)>MAX_ROWS: fail('Слишком много строк.')
        return rows
    except csv.Error: fail('Повреждённый CSV.')


def validate(db, user, manifest, content, filename):
    account=db.scalar(select(Account).where(Account.tenant_id==user['tenant_id'],Account.id==manifest.account_id,Account.provider=='wb'))
    if account is None: raise HTTPException(404,'Кабинет WB не найден.')
    if not manifest.full_report_confirmed: fail('Подтвердите, что файл содержит весь отчёт из кабинета.')
    if not manifest.since<=manifest.until<today() or (manifest.until-manifest.since).days>365: fail('Укажите закрытый период до 366 дней.')
    rows=parse(content,filename)
    if len(rows)!=manifest.expected_rows: fail('Число строк не совпадает с контрольным числом из кабинета.')
    seen=set(); total=Decimal(0); normalized=[]
    for index, source in enumerate(rows,1):
        if not isinstance(source,dict) or any(key not in source for key in REQUIRED):
            fail(f'Строка {index}: не хватает полей контракта WB; нужен исходный файл с rrdId и денежными столбцами.')
        row=dict(source)
        identity=str(row.get('rrdId') or '')
        if not IDENTITY.fullmatch(identity) or identity in seen: fail(f'Строка {index}: отсутствует или повторяется rrdId.')
        seen.add(identity)
        for key,value in {'reportId':manifest.report_id,'dateFrom':str(manifest.since),'dateTo':str(manifest.until),
                          'currency':manifest.currency,'reportType':manifest.report_type}.items():
            if row.get(key) not in (None,'') and str(row[key])!=str(value): fail(f'Строка {index}: {key} не совпадает с отчётом.')
            row[key]=value
        try:
            day=date.fromisoformat(str(row.get('rrDate'))[:10])
            if not manifest.since<=day<=manifest.until: raise ValueError()
            for key in ('rrdId','nmId','quantity'):
                value=str(row[key])
                if not value.isascii() or not value.isdigit() or len(value)>20: raise ValueError()
                row[key]=int(value)
                if key=='quantity' and row[key]>2147483647: raise ValueError()
            for key in (*MONEY_FIELDS, 'installmentCofinancingAmount', 'paymentSchedule'):
                if isinstance(row.get(key),str): row[key]=row[key].replace('\xa0','').replace(' ','').replace(',','.')
            if any(amount(row,key) for key in ('installmentCofinancingAmount','paymentSchedule')):
                fail(f'Строка {index}: есть корректировки, для которых ещё не подтверждена формула.')
            values=split(row)
            if any(amount(row,key)!=amount(row,key).quantize(Decimal('.01')) for key in MONEY_FIELDS): raise ValueError()
        except (ValueError,ArithmeticError,TypeError,ResponseError): fail(f'Строка {index}: проверьте даты, количества и денежные значения.')
        total+=values['payout']; normalized.append(row)
    if total!=manifest.expected_payout: fail('Начисление не совпадает с контрольной суммой кабинета. Импорт остановлен.')
    file_hash=hashlib.sha256(content).hexdigest()
    fingerprint=digest({'manifest':manifest.model_dump(mode='json'),'rows':normalized,'file_sha256':file_hash})
    return normalized, {'preview_hash':fingerprint,'file_sha256':file_hash,
        'rows':len(normalized),'payout':str(total.quantize(Decimal('.01'))),'currency':manifest.currency,
        'report_id':manifest.report_id,'coverage_scope':'report_only','source_ref':manifest.source_ref}


def apply(db,user,manifest,content,filename,preview_hash):
    # Scope lock before deduplication, also a write fence on SQLite.
    changed=db.execute(update(Account).where(Account.tenant_id==user['tenant_id'],Account.id==manifest.account_id,
        Account.provider=='wb').values(updated_at=now()))
    if changed.rowcount!=1: raise HTTPException(404,'Кабинет WB не найден.')
    rows,preview=validate(db,user,manifest,content,filename)
    if preview_hash!=preview['preview_hash']: raise HTTPException(409,'Файл или контрольные данные изменились. Повторите проверку.')
    previous=list(db.scalars(select(Job).where(Job.tenant_id==user['tenant_id'],Job.account_id==manifest.account_id,
        Job.kind=='finance',Job.status=='imported')))
    for job in previous:
        imported=(job.result or {}).get('cabinet_import')
        if imported and imported.get('report_id')==manifest.report_id:
            if imported['preview_hash']!=preview_hash: raise HTTPException(409,'Уже загружена другая версия этого отчёта; нужна отдельная сверка исправления.')
            return {**preview,'source_file_id':imported.get('source_file_id'),'job_id':job.id,'duplicate':True}
    job=Job(tenant_id=user['tenant_id'],account_id=manifest.account_id,stream_id='cabinet:'+manifest.account_id,
        kind='finance',since=manifest.since,until=manifest.until,status='imported',next_attempt_at=now(),pages=1,
        checkpoint={'fetched':True},result={'coverage_scope':'report_only','cabinet_import':preview})
    db.add(job);db.flush()
    mime='application/json' if filename.lower().endswith('.json') else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' if filename.lower().endswith('.xlsx') else 'text/csv'
    source_file=Attachment(tenant_id=user['tenant_id'],object_type='wb_finance_report',object_id=job.id,
        object_version=1,file_name=filename,mime_type=mime,size=len(content),sha256=preview['file_sha256'],
        note=manifest.source_ref,creator=user['id'],data=content)
    db.add(source_file);db.flush()
    preview={**preview,'source_file_id':source_file.id}
    job.result={'coverage_scope':'report_only','cabinet_import':preview}
    db.add(Page(tenant_id=user['tenant_id'],job_id=job.id,number=1,request_cursor={'source':'cabinet'},
        next_cursor={'fetched':True},payload=rows,payload_hash=digest(rows)))
    for row in rows:
        save_fact(db,job,str(row['rrdId']),str(row['nmId']) if row['nmId'] else '',date.fromisoformat(str(row['rrDate'])[:10]),
                  'unclassified',None,None,row)
    log(db,user,'wb_finance.report_imported',{**preview,'job_id':job.id,'account_id':manifest.account_id})
    db.flush()
    return {**preview,'job_id':job.id,'duplicate':False}
