"""Bounded projections of existing growth sources. Legacy mutations unchanged."""
from decimal import Decimal,InvalidOperation
from datetime import datetime,timezone
from sqlalchemy import String,LargeBinary,case,cast,func,select,and_,or_
from fastapi import HTTPException
from ..models import SKU
from ..workspace_models import Review,ContentCard,Idea
from ..security import permissions
from ..domains.growth import scrub,idea_dict
from .pagination import Cursor,CursorError,decode,encode,fingerprint,utc
from .search import contains_text

KINDS={'reviews':(Review,'reviews.read',('new','draft','escalated')),
    'content-cards':(ContentCard,'content.read',('draft','approved')),
    'ideas':(Idea,'ideas.read',('draft','committee','approved','rejected'))}
WEIGHTS={'demand_growth','competition','margin','fit','social','season_risk'}
def now():return datetime.now(timezone.utc)
def bytes_size(db,column):
    text=cast(column,String)
    return func.octet_length(text) if db.get_bind().dialect.name=='postgresql' else func.length(cast(text,LargeBinary))
def bounded(db,column,maximum):return case((bytes_size(db,column)<=maximum,column),else_=None)
def config(kind):
    if kind not in KINDS:raise HTTPException(404,'Раздел не найден')
    return KINDS[kind]
def authorize(user,kind):
    model,right,statuses=config(kind)
    if right not in permissions(user):raise HTTPException(403,'Недостаточно прав для раздела')
    return model,statuses
def conditions(db,user,kind,status,channel,sku_id,q):
    model,statuses=authorize(user,kind)
    if status is not None and status not in statuses:raise HTTPException(422,'Неизвестный статус раздела')
    if kind=='ideas' and (channel is not None or sku_id is not None):raise HTTPException(422,'У идей нет фильтра SKU или площадки')
    predicates=[model.tenant_id==user['tenant_id']]
    if status is not None:predicates.append(model.status==status)
    if channel is not None:predicates.append(model.channel==channel)
    if sku_id is not None:predicates.append(model.sku_id==sku_id)
    if q is not None:predicates.append(contains_text(db,[model.text if kind=='reviews' else model.title],q))
    return model,predicates

def metadata(db,user,kind):
    model,_=authorize(user,kind)
    fields=[model.id,model.status,model.version,model.created_at,model.updated_at]
    if kind=='reviews':fields += [model.sku_id,model.channel,model.rating,model.safety_flag,func.substr(model.text,1,200).label('excerpt')]
    else:fields += [func.substr(model.title,1,200).label('title')]
    if kind=='content-cards':fields += [model.sku_id,model.channel]
    query=select(*fields)
    if kind!='ideas':
        query=query.add_columns(SKU.id.label('parent_id'),func.substr(SKU.code,1,64).label('sku_code'),func.substr(SKU.name,1,200).label('sku_name'),SKU.status.label('sku_status'),SKU.version.label('sku_version'))
        query=query.outerjoin(SKU,and_(SKU.tenant_id==user['tenant_id'],SKU.id==model.sku_id))
    return query

def paged(db,user,kind,filters,limit,token):
    model,predicates=conditions(db,user,kind,**filters)
    digest=fingerprint('growth-'+kind,user['tenant_id'],user['id'],user['roles'],sorted(permissions(user)),filters)
    try:bookmark=decode(token,digest) if token is not None else None
    except CursorError as error:raise HTTPException(422,str(error)) from None
    at=bookmark.as_of if bookmark else now();query=metadata(db,user,kind).where(*predicates,model.created_at<=at)
    if bookmark:query=query.where(or_(model.created_at<bookmark.created_at,and_(model.created_at==bookmark.created_at,model.id<bookmark.identity)))
    rows=db.execute(query.order_by(model.created_at.desc(),model.id.desc()).limit(limit+1)).mappings().all();more=len(rows)>limit;rows=rows[:limit]
    items=[]
    for row in rows:
        item=dict(row)
        if kind=='reviews':item['excerpt']=scrub(item['excerpt']);item['excerpt_basis']='first_200_registered_characters_not_full_review'
        if kind!='ideas':item['parent_available']=item.pop('parent_id') is not None
        items.append(item)
    cursor=encode(Cursor(utc(rows[-1]['created_at']),rows[-1]['id'],at,digest)) if more else None
    return {'items':items,'next_cursor':cursor,'has_more':more,'limit':limit,'as_of':at.isoformat(),
        'consistency':'created_at_upper_bound_current_rows_not_snapshot','cursor_signed':False}

def summary(db,user,kind,filters):
    model,predicates=conditions(db,user,kind,**filters);_,_,statuses=config(kind)
    columns=[func.count()]+[func.count().filter(model.status==status) for status in statuses]+[func.count().filter(model.status.not_in(statuses))]
    totals=db.execute(select(*columns).where(*predicates)).one()
    return {'total':totals[0],'by_status':{status:totals[index+1] for index,status in enumerate(statuses)},
        'unknown_status_count':totals[-1],
        'as_of':now().isoformat(),'basis':'current_registered_rows_not_external_realtime','trend':None,'trend_missing_reason':'no_comparable_history'}

def exact(db,user,kind,identity):
    model,_=authorize(user,kind);query=metadata(db,user,kind)
    if kind=='reviews':query=query.add_columns(bounded(db,model.text,16384).label('text'),bounded(db,model.draft,16384).label('draft'))
    elif kind=='content-cards':query=query.add_columns(bounded(db,model.description,16384).label('description'),bounded(db,model.facts,2097152).label('facts'))
    else:query=query.add_columns(bounded(db,model.concept,16384).label('concept'),bounded(db,model.reason,8192).label('reason'),bounded(db,model.components,16384).label('components'),
        case((model.price.between(Decimal('.01'),Decimal('9999999999999999.99')),model.price),else_=None).label('price'),
        case((model.cost.between(Decimal('0'),Decimal('9999999999999999.99')),model.cost),else_=None).label('cost'),
        case((model.fees_pct.between(0,100),model.fees_pct),else_=None).label('fees_pct'),
        case((model.min_margin_pct.between(0,100),model.min_margin_pct),else_=None).label('min_margin_pct'))
    row=db.execute(query.where(model.tenant_id==user['tenant_id'],model.id==identity)).mappings().first()
    if row is None:raise HTTPException(404,'Объект не найден')
    item=dict(row);reasons={}
    if kind!='ideas':item['parent_available']=item.pop('parent_id') is not None
    for key in ('text','draft','description','concept','reason'):
        if key not in item:continue
        cap=2000 if key=='reason' else 4000
        if item[key] is None or len(item[key])>cap:item[key]=None;reasons[key]='missing_or_oversized_registered_source'
        elif kind=='reviews':item[key]=scrub(item[key])
    if kind=='reviews':item['excerpt']=scrub(item['excerpt'])
    if kind=='content-cards':
        facts=item['facts']
        if not isinstance(facts,dict) or len(facts)>50 or any(not isinstance(k,str) or not isinstance(v,str) or len(k)>100 or len(v)>500 for k,v in facts.items()):
            item['facts']=None;reasons['facts']='missing_invalid_or_oversized_registered_source'
        item['publication_basis']='internal_status_no_external_publication_verification'
    if kind=='ideas':
        for key in ('price','cost','fees_pct','min_margin_pct'):item[key]=str(item[key]) if item[key] is not None else None
        components=item['components'];valid=isinstance(components,dict) and set(components)<=WEIGHTS
        if valid:
            try:valid=all(type(v) in (str,int) and len(str(v))<=100 and Decimal(str(v)).is_finite() and Decimal(0)<=Decimal(str(v))<=Decimal(1) for v in components.values())
            except (InvalidOperation,ValueError):valid=False
        if not valid:item['components']=None;reasons['components']='missing_invalid_or_oversized_registered_source'
        item.update(economics=None,score=None,contributions=None,score_source='Введённые командой оценки; рыночные источники не подключены')
        from types import SimpleNamespace
        try:
            numbers={k:Decimal(item[k]) for k in ('price','cost','fees_pct','min_margin_pct')}
            if any(not v.is_finite() for v in numbers.values()) or numbers['price']<=0 or numbers['cost']<0 or not 0<=numbers['fees_pct']<=100 or not 0<=numbers['min_margin_pct']<=100:raise ValueError('Invalid economics')
            old=idea_dict(SimpleNamespace(**{**item,**numbers,'components':components if valid else {}}));item['economics']=old['economics']
            if valid and set(components)==WEIGHTS:item['score']=old['score'];item['contributions']=old['contributions']
            else:reasons['score']='incomplete_registered_components'
        except (ValueError,TypeError,InvalidOperation,ZeroDivisionError,OverflowError):reasons['economics']='invalid_registered_economics'
    return {**item,'missing_reasons':reasons,'as_of':now().isoformat(),'read_only':True,'external_writes':0}
