"""Read-only document proposals and stock reconciliation on equal capture dates."""
from collections import defaultdict
from datetime import date,datetime,timedelta,time
from decimal import Decimal,InvalidOperation
from zoneinfo import ZoneInfo
from sqlalchemy import select
from ..models import SKU
from ..calculation_models import CalculationSourceRow as Row,CalculationImport as Batch
from ..marketplace_work_models import MarketplaceAccount as Account,MarketplaceOffer as Offer,MarketplaceJob as Job,MarketplacePage as Page
from .access_scope_guard import sku_predicates,context_for_actor
from .marketplace_work import instant
from .offer_units import confirmed_factor

MOSCOW=ZoneInfo('Europe/Moscow')


def number(value):
    try:
        if value is None or isinstance(value,bool):return None
        result=Decimal(str(value).strip().replace(' ','').replace(',','.'))
        return result if result.is_finite() and result>=0 else None
    except (InvalidOperation,ValueError):return None


def suggestions(db,user):
    tenant=user['tenant_id']
    products={s.id:s for s in db.scalars(select(SKU).where(*sku_predicates(db,context_for_actor(user)),SKU.status.not_in(('paused', 'archived'))))}
    by_name=defaultdict(list)
    for sku in products.values():by_name[sku.name.strip().casefold()].append(sku.id)
    batches={b.id:b for b in db.scalars(select(Batch).where(Batch.tenant_id==tenant))}
    result=[]
    # These are product/commercial sheets only. Bank/budget rows are excluded.
    rows=db.scalars(select(Row).where(Row.tenant_id==tenant,Row.sheet.in_(('Производители','Основной','План_Аня_Маша','Прошедшие дегустации','закуп'))).order_by(Row.import_id,Row.source_line).limit(5001))
    for row in rows:
        p=row.payload or {};raw=p.get('raw') or {}
        if row.sheet=='закуп':continue  # Monthly monetary plan, not a confirmed SKU MOQ or unit price.
        if row.sheet=='Производители':
            if row.source_line<=1:continue
            name=str(raw.get('D') or raw.get('C') or '')
            values={'supplier_name':raw.get('B'),'moq':str(number(raw.get('T'))) if number(raw.get('T')) is not None else None,
                    'unit_price':str(number(raw.get('P'))) if number(raw.get('P')) is not None else None,
                    'shelf_life_text':str(raw.get('M') or '')+' мес.' if raw.get('M') else None}
        else:
            if row.kind!='candidate':continue
            name=str(p.get('name') or '')
            values={'supplier_name':p.get('supplier'),'moq':p.get('moq'),'unit_price':p.get('cost'),'shelf_life_text':p.get('shelf_life')}
        if not name.strip() or not any(values.values()):continue
        matches=[row.sku_id] if row.sku_id in products else by_name.get(name.strip().casefold(),[])
        choices=[{'id':s['id'],'name':s['name'],'code':s['code']} for s in p.get('suggestions',[]) if s.get('id') in products]
        if not matches and not choices and row.sheet!='Производители':continue
        batch=batches.get(row.import_id)
        result.append({'id':row.id,'name':name,'sku_id':matches[0] if len(matches)==1 else None,'suggestions':choices,
                       'source_ref':(batch.source_ref+' · ' if batch else '')+row.sheet+' · строка '+str(row.source_line),
                       'sheet':row.sheet,'source_line':row.source_line,**values,'confirmed':False})
    return {'items':result,'note':'Предложения требуют выбора товара, проверки единиц и явного сохранения. Лист «закуп» содержит месячный денежный план; он не задаёт MOQ и цену единицы. Витрины WB/Ozon содержат розничные цены и рекомендации, а не подтверждённые закупочные условия.'}


def stock_check(db,user):
    tenant=user['tenant_id']
    products={s.id:s for s in db.scalars(select(SKU).where(*sku_predicates(db,context_for_actor(user)),SKU.status.not_in(('paused', 'archived'))))}
    batches={b.id:b for b in db.scalars(select(Batch).where(Batch.tenant_id==tenant))}
    accounts={a.id:a for a in db.scalars(select(Account).where(Account.tenant_id==tenant,Account.provider=='ozon'))}
    offers={(o.account_id,o.external_sku):o for o in db.scalars(select(Offer).where(Offer.tenant_id==tenant,Offer.account_id.in_(accounts),Offer.sku_id.in_(products)))} if accounts else {}
    rows=[r for r in db.scalars(select(Row).where(Row.tenant_id==tenant,Row.kind=='procurement',Row.sheet.like('%OZON%Replenishment%')).order_by(Row.import_id,Row.source_line)) if r.sku_id is None or r.sku_id in products]
    # Only retained successful full snapshots of that exact Moscow date count.
    dates=set()
    for row in rows:
        batch=batches.get(row.import_id)
        try:dates.add(date.fromisoformat(batch.metadata_snapshot.get('captured_on','')))
        except (ValueError,AttributeError):pass
    captures={}
    if dates:
        for job in db.scalars(select(Job).where(Job.tenant_id==tenant,Job.account_id.in_(accounts),Job.kind=='stocks',Job.status=='done',
                Job.updated_at>=datetime.combine(min(dates),time.min,MOSCOW),Job.updated_at<datetime.combine(max(dates)+timedelta(days=1),time.min,MOSCOW))):
            day=instant(job.updated_at).astimezone(MOSCOW).date();key=(job.account_id,day)
            if day in dates and (key not in captures or instant(job.updated_at)>instant(captures[key].updated_at)):captures[key]=job
    capture_ids={j.id:key for key,j in captures.items()};totals=defaultdict(lambda:defaultdict(int));pages=defaultdict(int);invalid=set()
    if capture_ids:
        for job_id,payload in db.execute(select(Page.job_id,Page.payload).where(Page.tenant_id==tenant,Page.job_id.in_(capture_ids))):
            key=capture_ids[job_id];pages[key]+=1
            for raw in payload:
                offer=offers.get((key[0],str(raw.get('sku') or '')))
                if not offer:continue
                count=raw.get('available_stock_count')
                factor=confirmed_factor(offer)
                if type(count) is not int or count<0 or factor is None:invalid.add((key,offer.sku_id));continue
                totals[key][offer.sku_id]+=count*factor
    result=[]
    for row in rows:
        batch=batches.get(row.import_id);p=row.payload or {};raw=p.get('raw') or {};sku=products.get(row.sku_id)
        try:day=date.fromisoformat(batch.metadata_snapshot.get('captured_on',''))
        except (ValueError,AttributeError):day=None
        linked=[o for o in offers.values() if sku and o.sku_id==sku.id and o.article.casefold()==str(p.get('code') or '').casefold()]
        factor={confirmed_factor(o) for o in linked};source=number(raw.get('N'));api=None;reason=None
        if sku is None:reason='Артикул документа ещё не сопоставлен с товаром'
        elif day is None:reason='Нет даты снимка документа'
        elif len(factor)!=1 or None in factor:reason='Не подтверждены единицы продажи или связь артикула'
        elif not linked:reason='Нет подтверждённого предложения Ozon'
        elif any((o.account_id,day) not in captures or pages[o.account_id,day]!=captures[o.account_id,day].pages or ((o.account_id,day),sku.id) in invalid for o in linked):reason='Нет полного сохранённого снимка API на ту же дату'
        elif source is None:reason='Остаток документа не является числом'
        else:
            source*=Decimal(next(iter(factor)))
            api=sum(totals[o.account_id,day][sku.id] for o in {x.account_id:x for x in linked}.values())
        state='unknown' if api is None else 'match' if source==api else 'mismatch'
        result.append({'sku_id':sku.id if sku else None,'name':sku.name if sku else p.get('name') or 'Товар документа','code':sku.code if sku else p.get('code') or '',
                       'source_row_id':row.id,'sheet':row.sheet,'source_line':row.source_line,
                       'source_date':str(day) if day else None,'source_stock':str(source) if source is not None else None,'source_inbound':str(number(raw.get('S'))) if number(raw.get('S')) is not None else None,
                       'api_stock':api,'difference':str(Decimal(api)-source) if api is not None else None,'state':state,'reason':reason})
    return {'items':result,'summary':{state:sum(r['state']==state for r in result) for state in ('match','mismatch','unknown')},
            'basis':'retained_complete_ozon_capture_on_document_capture_moscow_date',
            'note':'Дата документа — дата его зафиксированного снимка. Сравниваются только полные сохранённые снимки API за тот же день МСК и подтверждённые единицы. Текущий остаток не заменяет исторический. Данные документа не меняют остатки API.'}


def supplier_search_hints(db, user, product):
    """Publicity is unknown: display relevant import rows locally as unverified hints."""
    from .idea_market_research import words

    tenant = user['tenant_id']
    terms = set(words(product))
    visible = select(SKU.id).where(*sku_predicates(db, context_for_actor(user)))
    matches = []
    for row in db.scalars(select(Row).where(
        Row.tenant_id == tenant,
        ((Row.sheet == 'Производители') & (Row.source_line > 1)) |
        ((Row.kind == 'candidate') & Row.sheet.not_in(('закуп', 'Производители'))),
        Row.sku_id.is_(None) | Row.sku_id.in_(visible),
    ).order_by(Row.sheet, Row.source_line, Row.id).limit(5000)):
        payload = row.payload or {}
        raw = payload.get('raw') or {}
        name = str(raw.get('B') if row.sheet == 'Производители' else payload.get('supplier') or '').strip()
        item = str((raw.get('D') or raw.get('C') or '') if row.sheet == 'Производители' else payload.get('name') or '')
        common = terms & set(words(item + ' ' + name))
        if name and name != 'None' and common:
            matches.append((len(common), name, row.sheet, row.source_line))
    found = {}
    for _, name, sheet, line in sorted(matches, key=lambda entry: (-entry[0], entry[1], entry[2], entry[3])):
        found.setdefault(name.casefold(), {'name': name[:200], 'source': f'{sheet} · строка {line}', 'kind': 'import'})
    return list(found.values())[:12]
