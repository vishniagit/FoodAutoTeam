"""Comparable observed buyer prices and labelled marketplace benchmarks."""
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from statistics import median
from urllib.parse import urlsplit, urlunsplit
import json

from fastapi import HTTPException
from sqlalchemy import select, func
from ..competition_models import CompetitionFloor as Floor, CompetitionObservation as Observation, CompetitionWatch as Watch
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer, MarketplaceStream as Stream
from ..models import SKU, now
from ..security import permissions
from .audit import log
from .pagination import utc

NAMES = {'wb':'Wildberries','ozon':'Ozon','ym':'Яндекс Маркет'}
AGE = timedelta(hours=48)


def exact(value):
    try:
        if isinstance(value, bool): return None
        amount = Decimal(str(value))
        return amount if amount.is_finite() and 0 < amount < Decimal('1000000000000000') else None
    except (ValueError, InvalidOperation): return None


def price(value): return format(value.quantize(Decimal('.01')), '.2f') if value is not None else None


def offer(db, tenant, identity, *, lock=False):
    query=select(Offer).where(Offer.tenant_id==tenant,Offer.id==identity)
    row=db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if not row: raise HTTPException(404,'Предложение не найдено')
    return row


def watch(db, tenant, identity, *, lock=False):
    query=select(Watch).where(Watch.tenant_id==tenant,Watch.id==identity)
    row=db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if not row: raise HTTPException(404,'Конкурент не найден')
    return row


def safe_url(value, provider):
    try:
        parts=urlsplit(value)
        domains={'wb':('wildberries.ru','wb.ru'),'ozon':('ozon.ru',),'ym':('market.yandex.ru','market.yandex.com')}
        host=parts.hostname or ''
        if parts.scheme!='https' or parts.username or parts.password or parts.port not in (None,443): raise ValueError()
        if not any(host==domain or host.endswith('.'+domain) for domain in domains[provider]): raise ValueError()
        if not parts.path.strip('/'): raise ValueError()
        return urlunsplit(('https',host,parts.path,parts.query,''))
    except (ValueError, KeyError): raise HTTPException(422,'Нужна HTTPS-ссылка на карточку выбранной площадки') from None


def add_watch(db,user,body):
    offer(db,user['tenant_id'],body.offer_id)
    values=body.model_dump();values['url']=safe_url(body.url,body.provider)
    values['own_quantity']=values['own_quantity'].normalize();values['rival_quantity']=values['rival_quantity'].normalize()
    source_key=sha256(json.dumps(values,sort_keys=True,default=str).encode()).hexdigest()
    existing=db.scalar(select(Watch).where(Watch.tenant_id==user['tenant_id'],Watch.source_key==source_key).with_for_update().execution_options(populate_existing=True))
    if existing: return existing
    row=Watch(tenant_id=user['tenant_id'],source_key=source_key,**values);db.add(row);db.flush()
    log(db,user,'competition.watch_added',{'watch_id':row.id,'offer_id':row.offer_id,'provider':row.provider})
    return row


def observe(db,user,row,body):
    if utc(body.observed_at)>now()+timedelta(minutes=5): raise HTTPException(422,'Дата наблюдения находится в будущем')
    existing=db.scalar(select(Observation).where(Observation.tenant_id==user['tenant_id'],Observation.request_key==body.request_key))
    if existing:
        same=existing.watch_id==row.id and all(getattr(existing,k)==getattr(body,k) for k in ('price','own_price','delivery','available','condition','note')) and utc(existing.observed_at)==utc(body.observed_at)
        if not same: raise HTTPException(409,'Этот ключ уже использован для другого наблюдения')
        return existing
    if not row.enabled: raise HTTPException(422,'Сначала возобновите наблюдение за конкурентом')
    values=body.model_dump();values['observed_at']=utc(body.observed_at)
    saved=Observation(tenant_id=user['tenant_id'],watch_id=row.id,actor=user['id'],**values);db.add(saved);db.flush()
    log(db,user,'competition.price_observed',{'watch_id':row.id,'observation_id':saved.id})
    return saved


def observation_data(row):
    return {'id':row.id,'observed_at':utc(row.observed_at),'price':price(row.price),'own_price':price(row.own_price),
            'delivery':price(row.delivery),'available':row.available,'condition':row.condition,'note':row.note,
            'source':'file' if row.request_key.startswith('import:') else 'manual'}


def watch_data(row,latest=None):
    data={key:getattr(row,key) for key in ('id','offer_id','provider','seller','url','region','unit','enabled','version')}
    data.update(own_quantity=str(row.own_quantity),rival_quantity=str(row.rival_quantity),latest=observation_data(latest) if latest else None)
    fresh=bool(latest and now()-utc(latest.observed_at)<=AGE)
    comparable=bool(fresh and row.enabled and latest.available is True and latest.condition=='regular')
    normalized=latest.price/row.rival_quantity if latest else None
    own=latest.own_price/row.own_quantity if latest and latest.own_price is not None else None
    data.update(fresh=fresh,comparable=comparable,price_per_unit=price(normalized),own_price_per_unit=price(own),
                gap_percent=str(((own/normalized-1)*100).quantize(Decimal('.1'))) if comparable and own is not None else None,
                gap_alert=bool(comparable and own is not None and own>=normalized*Decimal('1.05')),
                equivalent_price=price(normalized*row.own_quantity) if comparable else None)
    return data


def benchmark(account,raw):
    if account.provider=='ym':
        rec=raw.get('_market_recommendation') or {}
        thresholds=(rec.get('recommendation') or {}).get('competitivenessThresholds') or {}
        target=thresholds.get('optimalPrice') or {}
        amount=exact(target.get('value')) if target.get('currencyId') in ('RUR','RUB') else None
        return {'kind':'ym_recommendation','label':'Порог привлекательной цены Маркета','price':price(amount),'basis':'seller',
                'status':(rec.get('offer') or {}).get('competitiveness'),'source_scope':'market_assessment','source_updated_at':None}
    if account.provider=='ozon':
        indexes=raw.get('price_indexes') or {}
        external=indexes.get('external_index_data') or {}
        own=indexes.get('self_marketplaces_index_data') or {}
        external_price=exact(external.get('min_price',external.get('minimal_price')))
        own_price=exact(own.get('min_price',own.get('minimal_price')))
        currency=external.get('min_price_currency',external.get('minimal_price_currency'))
        if currency not in (None,'RUB','RUR'): external_price=None
        scope='own' if external_price and own_price==external_price else 'external'
        return {'kind':'ozon_index','label':'Собственная цена на другой площадке' if scope=='own' else 'Внешний ориентир Ozon',
                'price':price(external_price),'basis':'buyer','status':indexes.get('color_index'),'source_scope':scope,'source_updated_at':None}
    return {'kind':'manual','label':'Добавьте выбранных конкурентов','price':None,'basis':'buyer','status':None,'source_scope':'none','source_updated_at':None}


def signals(fact,fresh,floor,observations):
    result=[]
    if fact is None or fact.amount is None:result.append({'code':'price_missing','title':'Цена продавца не загружена','tone':'warning'})
    elif fact.amount<=0:result.append({'code':'invalid_price','title':'Проверьте нулевую или отрицательную цену','tone':'error'})
    if fact is not None and not fresh:result.append({'code':'price_stale','title':'Обновите цены площадки','tone':'warning'})
    if floor and fact is not None and fact.amount is not None and fact.amount<floor.price:
        result.append({'code':'below_floor','title':'Сохранённая цена ниже допустимой','tone':'error'})
    if any(w.get('gap_alert') for w in observations):
        result.append({'code':'competitor_cheaper','title':'Наша цена за единицу выше конкурента на 5% или больше','tone':'warning'})
    if any(w['enabled'] and (not w['latest'] or not w['fresh']) for w in observations):
        result.append({'code':'observation_due','title':'Пора проверить выбранных конкурентов','tone':'warning'})
    return result


def overview(db,user):
    tenant=user['tenant_id'];rights=permissions(user)
    accounts={a.id:a for a in db.scalars(select(Account).where(Account.tenant_id==tenant,Account.provider.in_(NAMES)))}
    offers=list(db.scalars(select(Offer).where(Offer.tenant_id==tenant,Offer.account_id.in_(accounts))))
    skus={s.id:s for s in db.scalars(select(SKU).where(SKU.tenant_id==tenant))}
    facts={}
    for fact in db.scalars(select(Fact).where(Fact.tenant_id==tenant,Fact.kind=='prices').order_by(Fact.updated_at.desc(),Fact.id)):
        facts.setdefault((fact.account_id,fact.external_sku),fact)
    benchmarks={}
    for fact in db.scalars(select(Fact).where(Fact.tenant_id==tenant,Fact.kind=='price_benchmarks').order_by(Fact.updated_at.desc(),Fact.id)):
        benchmarks.setdefault((fact.account_id,fact.external_sku),fact.raw)
    streams={s.account_id:s for s in db.scalars(select(Stream).where(Stream.tenant_id==tenant,Stream.kind=='prices'))}
    watches=list(db.scalars(select(Watch).where(Watch.tenant_id==tenant).order_by(Watch.created_at,Watch.id)))
    latest={}
    ranked=select(Observation.id,func.row_number().over(partition_by=Observation.watch_id,order_by=(Observation.observed_at.desc(),Observation.created_at.desc(),Observation.id.desc())).label('position')).where(Observation.tenant_id==tenant).subquery()
    for row in db.scalars(select(Observation).join(ranked,Observation.id==ranked.c.id).where(ranked.c.position==1)):
        latest[row.watch_id]=row
    by_offer={}
    for row in watches: by_offer.setdefault(row.offer_id,[]).append(watch_data(row,latest.get(row.id)))
    floors={r.offer_id:r for r in db.scalars(select(Floor).where(Floor.tenant_id==tenant))} if 'finance.read' in rights else {}
    rows=[]
    for own in offers:
        account=accounts[own.account_id];fact=facts.get((own.account_id,own.external_sku));stream=streams.get(account.id)
        sku=skus.get(own.sku_id);raw=fact.raw if fact else {}
        if account.provider=='ym' and (own.account_id,own.external_sku) in benchmarks:
            raw={**raw,'_market_recommendation':benchmarks[own.account_id,own.external_sku]}
        guide=benchmark(account,raw);floor=floors.get(own.id)
        fresh=bool(stream and stream.last_success_at and now()-utc(stream.last_success_at)<=AGE and not stream.error)
        target=exact(guide['price'])
        suggestion=None;state='no_benchmark'
        if target is not None:
            state='reference_only'
            if guide['basis']=='seller' and fresh:
                state='needs_floor' if floor is None else 'below_floor' if target<floor.price else 'review'
                if state=='review': suggestion=price(target)
        if not fresh: state='stale'
        observations=by_offer.get(own.id,[])
        # Compare only explicitly matching regions, measures and pack sizes.
        groups={}
        for item in observations:
            if item['comparable']:
                key=(item['region'],item['unit'],item['own_quantity'])
                groups.setdefault(key,[]).append(Decimal(item['equivalent_price']))
        comparison=[{'region':key[0],'unit':key[1],'own_quantity':key[2],'competitors':len(values),'minimum':price(min(values)),'median':price(Decimal(median(values)))} for key,values in groups.items()]
        rows.append({'offer_id':own.id,'sku_id':own.sku_id,'provider':account.provider,'external_sku':own.external_sku,
            'name':own.name or (sku.name if sku else own.article),'current_price':price(fact.amount) if fact else None,
            'captured_at':stream.last_success_at if stream else None,'source_error':stream.error if stream else None,'fresh':fresh,
            'benchmark':guide,'watches':observations,'comparisons':comparison,'suggestion':suggestion,'state':state,
            'signals':signals(fact,fresh,floor,observations),
            **({'floor':{'price':price(floor.price),'source_note':floor.source_note,'version':floor.version} if floor else None} if 'finance.read' in rights else {})})
    rows.sort(key=lambda r:(r['name'],list(NAMES).index(r['provider']),r['external_sku']))
    return {'items':rows,'providers':[{'id':key,'name':value} for key,value in NAMES.items()],
            'summary':{'offers':len(rows),'with_benchmark':sum(r['benchmark']['price'] is not None for r in rows),
                       'watches':len(watches),'fresh_observations':sum(watch_data(w,latest.get(w.id))['comparable'] for w in watches),
                       'needs_review':sum(bool(r['signals']) for r in rows)},
            'max_age_hours':48,'can_write':'sales.write' in rights,'can_finance':'finance.read' in rights,'can_floor':'finance.write' in rights,
            'can_refresh':'marketplace_reports.sync' in rights,'can_task':{'sales.write','tasks.write'}<=rights}
