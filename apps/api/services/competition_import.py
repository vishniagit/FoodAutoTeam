"""Bounded competitor XLSX/CSV preview and atomic, repeatable import."""
import base64
import binascii
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
import json
import re
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from ..competition_models import CompetitionObservation as Observation, CompetitionWatch as Watch
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer
from ..models import now
from . import competition
from .audit import log
from .calculation_import import read_file
from .pagination import utc

MAX_BYTES=2*1024*1024
MAX_ROWS=500
COLUMNS={
 'own_provider':'Наша площадка','own_sku':'Наш SKU площадки','own_name':'Наш товар',
 'provider':'Площадка конкурента','seller':'Продавец','url':'Ссылка','region':'Регион','unit':'Единица',
 'own_quantity':'Объём нашей упаковки','rival_quantity':'Объём конкурента','price':'Цена конкурента',
 'own_price':'Наша цена покупателя','delivery':'Доставка','available':'Наличие','condition':'Условия цены',
 'observed_at':'Проверено','note':'Примечание',
}
ALIASES={**{key.casefold():key for key in COLUMNS},**{value.casefold():key for key,value in COLUMNS.items()}}
REQUIRED={'own_provider','own_sku','provider','seller','url','region','unit','own_quantity','rival_quantity','price','condition','observed_at'}
PROVIDERS={'wb':'wb','wildberries':'wb','вб':'wb','ozon':'ozon','озон':'ozon','ym':'ym','яндекс маркет':'ym','яндекс':'ym'}
UNITS={'kg':'kg','кг':'kg','l':'l','л':'l','piece':'piece','шт':'piece','шт.':'piece'}


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str,separators=(',',':')).encode()).hexdigest()


def text(value): return str(value or '').strip()


def decimal(value):
    return text(value).replace('\u00a0','').replace(' ','').replace(',','.')


def flag(value):
    value=text(value).casefold()
    if value in ('да','yes','true','1','в наличии'):return True
    if value in ('нет','no','false','0','нет в наличии'):return False
    if value in ('','неизвестно','unknown'):return None
    raise ValueError('Наличие: да, нет или неизвестно')


def observed(value,zone):
    value=text(value)
    try: result=datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:
        try:result=datetime.strptime(value,'%d.%m.%Y %H:%M')
        except ValueError:raise ValueError('Проверено: укажите дату и время текстом, например 24.10.2026 12:30') from None
    if result.tzinfo is None:result=result.replace(tzinfo=ZoneInfo(zone))
    return utc(result)


def read(body):
    try:
        content=base64.b64decode(body.content_base64,validate=True)
        if len(content)>MAX_BYTES:raise ValueError('Файл больше 2 МБ')
        book=read_file(content,body.file_name)
        if sum(len(s['rows']) for s in book['sheets'])>MAX_ROWS+len(book['sheets']):raise ValueError('Не более 500 строк наблюдений')
    except (ValueError,binascii.Error,UnicodeError) as error:raise HTTPException(422,str(error)) from None
    return book,digest({'format':body.file_name.rsplit('.',1)[-1].lower(),'bytes':sha256(content).hexdigest(),'timezone':body.timezone,'schema':1})


def preview(db,user,body):
    from ..domains.competition import NewWatch,NewObservation
    book,source_hash=read(body);tenant=user['tenant_id'];rows=[];skipped=0
    accounts={a.id:a.provider for a in db.scalars(select(Account).where(Account.tenant_id==tenant,Account.provider.in_(competition.NAMES)))}
    offers={}
    for row in db.scalars(select(Offer).where(Offer.tenant_id==tenant,Offer.account_id.in_(accounts))):
        offers.setdefault((accounts[row.account_id],row.external_sku),[]).append(row)
    watches={w.source_key:w for w in db.scalars(select(Watch).where(Watch.tenant_id==tenant))}
    seen=set();events={};prepared=[]
    for sheet in book['sheets']:
        if not sheet['rows']:continue
        header=sheet['rows'][0];headers={};used=set()
        if any('formula' in cell for cell in header['cells']):raise HTTPException(422,'Замените формулы заголовков значениями')
        for cell in header['cells']:
            key=ALIASES.get(text(cell.get('v')).casefold())
            if key:
                if key in used:raise HTTPException(422,'Повторяется колонка '+COLUMNS[key])
                headers[re.sub(r'\d','',cell['cell'])]=key;used.add(key)
        missing=REQUIRED-used
        if missing:raise HTTPException(422,'На листе '+sheet['name']+' нет колонок: '+', '.join(COLUMNS[k] for k in sorted(missing)))
        for raw in sheet['rows'][1:]:
            fields={headers[re.sub(r'\d','',cell['cell'])]:cell.get('v') for cell in raw['cells'] if re.sub(r'\d','',cell['cell']) in headers}
            if not any(text(fields.get(key)) for key in ('provider','seller','url','price','observed_at')):
                skipped+=1;continue
            line={'sheet':sheet['name'],'row':raw['r'],'name':text(fields.get('own_name')),'own_provider':text(fields.get('own_provider')),
                  'own_sku':text(fields.get('own_sku')),'seller':text(fields.get('seller')),'price':text(fields.get('price')),'errors':[],'status':'ready'}
            rows.append(line)
            try:
                if any('formula' in cell for cell in raw['cells']):raise ValueError('Замените формулы значениями')
                provider=PROVIDERS.get(text(fields.get('own_provider')).casefold())
                external=text(fields.get('own_sku'))
                candidates=offers.get((provider,external),[])
                if not candidates and external.startswith("'"):candidates=offers.get((provider,external[1:]),[])
                if len(candidates)!=1:raise ValueError('Наш SKU площадки не найден однозначно в каталоге выбранной площадки')
                own=candidates[0];line['name']=own.name;line['own_provider']=provider
                rival=PROVIDERS.get(text(fields.get('provider')).casefold())
                unit=UNITS.get(text(fields.get('unit')).casefold())
                watch=NewWatch(offer_id=own.id,provider=rival,seller=fields.get('seller'),url=fields.get('url'),region=fields.get('region'),unit=unit,
                               own_quantity=decimal(fields.get('own_quantity')),rival_quantity=decimal(fields.get('rival_quantity')))
                watch.url=competition.safe_url(watch.url,watch.provider)
                watch.own_quantity=watch.own_quantity.normalize();watch.rival_quantity=watch.rival_quantity.normalize()
                key=sha256(json.dumps(watch.model_dump(),sort_keys=True,default=str).encode()).hexdigest()
                existing=watches.get(key)
                if existing and not existing.enabled:raise ValueError('Наблюдение за этим конкурентом приостановлено; сначала возобновите его')
                condition=text(fields.get('condition')).casefold()
                if condition not in ('regular','обычная','общедоступная','loyalty','карта','подписка'):raise ValueError('Условия цены: укажите общедоступная или карта')
                values=dict(observed_at=observed(fields.get('observed_at'),body.timezone),price=decimal(fields.get('price')),
                            own_price=decimal(fields.get('own_price')) or None,delivery=decimal(fields.get('delivery')) or None,
                            available=flag(fields.get('available')),condition='loyalty' if condition in ('loyalty','карта','подписка') else 'regular',note=text(fields.get('note')))
                observation=NewObservation(request_key='placeholder',**values)
                if observation.observed_at>now()+timedelta(minutes=5):raise ValueError('Дата проверки находится в будущем')
                canonical={k:(format(v.normalize(),'f') if isinstance(v,Decimal) else v) for k,v in observation.model_dump(exclude={'request_key'}).items()}
                event=(key,observation.observed_at)
                if event in events and events[event]!=canonical:raise ValueError('Противоречивые наблюдения одного конкурента на одно время проверки')
                events[event]=canonical
                observation.request_key='import:'+digest({'watch':key,'observation':canonical})
                duplicate=observation.request_key in seen
                seen.add(observation.request_key)
                saved=db.scalar(select(Observation).where(Observation.tenant_id==tenant,Observation.request_key==observation.request_key))
                line.update(status='duplicate' if duplicate else 'existing' if saved else 'ready',price=competition.price(observation.price),observed_at=observation.observed_at,
                            provider=watch.provider,region=watch.region,unit=watch.unit,own_quantity=str(watch.own_quantity),rival_quantity=str(watch.rival_quantity),available=observation.available)
                if not duplicate:prepared.append({'watch':watch,'observation':observation})
                line['_binding']={'offer_id':own.id,'offer_version':own.version,'watch_key':key,'request_key':observation.request_key}
            except (ValueError,ValidationError,HTTPException) as error:
                line['status']='error'
                line['errors']=[str(error.detail)] if isinstance(error,HTTPException) else [COLUMNS.get(str(e['loc'][0]),str(e['loc'][0]))+': проверьте значение' for e in error.errors()] if isinstance(error,ValidationError) else [str(error)]
    if not rows:raise HTTPException(422,'В файле нет наблюдений. Заполните данные конкурентов в шаблоне')
    binding=digest({'source_hash':source_hash,'rows':[{**row,'status':'valid' if row['status'] in ('ready','existing') else row['status']} for row in rows]})
    result={'source_hash':source_hash,'preview_hash':binding,'file_name':body.file_name,'timezone':body.timezone,
            'rows':[{k:v for k,v in row.items() if k!='_binding'} for row in rows],
            'summary':{key:sum(row['status']==key for row in rows) for key in ('ready','existing','duplicate','error')},'skipped':skipped,
            'can_apply':all(row['status']!='error' for row in rows)}
    return result,prepared


def apply(db,user,body):
    result,prepared=preview(db,user,body)
    if result['preview_hash']!=body.preview_hash:raise HTTPException(409,'Файл или сопоставление изменились. Повторите проверку')
    if not result['can_apply']:raise HTTPException(422,'Сначала исправьте строки с ошибками; данные не загружены')
    count=0
    for item in prepared:
        saved=db.scalar(select(Observation.id).where(Observation.tenant_id==user['tenant_id'],Observation.request_key==item['observation'].request_key))
        watch=competition.add_watch(db,user,item['watch'])
        competition.observe(db,user,watch,item['observation'])
        count+=saved is None
    log(db,user,'competition.file_imported',{'source_hash':result['source_hash'],'file_name':body.file_name,'created':count,'existing':len(prepared)-count})
    return {'created':count,'existing':len(prepared)-count,'source_hash':result['source_hash']}
