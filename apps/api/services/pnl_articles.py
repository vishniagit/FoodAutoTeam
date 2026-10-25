"""Reusable classifications and explicit monthly inputs. No external side effects."""
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select
from ..pnl_models import PnlArticle as Article,PnlCustomLine as Custom
from .audit import log
from .operations import claim
from .pnl_sources import money


def catalog(db,user):
    from .pnl import DEFINITIONS
    return {'items':[article_dict(r) for r in db.scalars(select(Article).where(Article.tenant_id==user['tenant_id']).order_by(Article.created_at,Article.id))],
            'parents':[{'code':c,'label':l,'group':g,'sign':s} for c,l,g,s in DEFINITIONS]}


def article_dict(r):return {'id':r.id,'name':r.name,'parent_code':r.parent_code,'active':r.active,'version':r.version}


def create(db,user,body):
    from .pnl import LABELS
    if body.parent_code not in LABELS:raise HTTPException(422,'Неизвестная основная статья')
    row=Article(tenant_id=user['tenant_id'],name=body.name,parent_code=body.parent_code)
    db.add(row);db.flush();log(db,user,'pnl.article_created',article_dict(row));return article_dict(row)


def update(db,user,id,body):
    row=db.scalar(select(Article).where(Article.tenant_id==user['tenant_id'],Article.id==id).with_for_update().execution_options(populate_existing=True))
    if not row:raise HTTPException(404,'Статья не найдена')
    if row.version!=body.version:raise HTTPException(409,'Справочник изменился; обновите его')
    before=article_dict(row);claim(db,row,body.version);row.name=body.name;row.active=body.active
    db.flush();log(db,user,'pnl.article_updated',{'before':before,'after':article_dict(row)});return article_dict(row)


def bindings(db,tenant,book):
    return list(db.scalars(select(Custom).where(Custom.tenant_id==tenant,Custom.month_id==book.id).order_by(Custom.position,Custom.id))) if book else []


def custom_dict(r):
    return {'article_id':r.article_id,'catalog_version':r.definition['catalog_version'],'effect':r.effect,'amount':money(r.amount),'source_note':r.source_note,'verified':r.verified,'source_proof':r.source_proof}


def apply(db,user,book,items,parents):
    """Omission preserves old-client composition; supplied lists replace it atomically."""
    if items is None:return
    old={r.article_id:r for r in bindings(db,user['tenant_id'],book)}
    wanted={item.article_id for item in items};changes=[]
    for id,row in old.items():
        if row.active and id not in wanted:
            changes.append({'action':'remove','definition':row.definition,'before':custom_dict(row)});row.active=False
    for position,item in enumerate(items):
        row=old.get(item.article_id)
        before=custom_dict(row) if row and row.active else None
        if row and row.active:
            if item.catalog_version!=row.definition['catalog_version']:raise HTTPException(409,'Определение статьи месяца изменилось; обновите форму')
        else:
            # Lock the selected catalog version against concurrent rename/archive.
            article=db.scalar(select(Article).where(Article.id==item.article_id,Article.tenant_id==user['tenant_id']).with_for_update().execution_options(populate_existing=True))
            if not article or not article.active:raise HTTPException(422,'Статья недоступна для добавления')
            if article.version!=item.catalog_version:raise HTTPException(409,'Статья справочника изменилась; выберите её снова')
            parent=parents[article.parent_code]
            definition={'name':article.name,'parent_code':article.parent_code,'group':parent['group'],'sign':parent['sign'],'catalog_version':article.version}
            if row:row.definition=definition
            else:
                row=Custom(tenant_id=user['tenant_id'],month_id=book.id,article_id=article.id,definition=definition,created_by=user['id']);db.add(row)
        parent=parents[row.definition['parent_code']]
        row.effect=item.effect;row.position=position;row.amount=item.amount;row.source_note=item.source_note;row.active=True
        row.verified=bool(item.verified and item.source_proof==parent['source_proof'])
        row.source_proof=item.source_proof
        after=custom_dict(row)
        if before!=after:changes.append({'action':'update' if before else 'attach','definition':row.definition,'before':before,'after':after})
    if changes:log(db,user,'pnl.custom_articles_saved',{'month':str(book.month),'version':book.version,'changes':changes})
    db.flush()


def expand(db,user,book,rows,blockers,month):
    parents={r['code']:r for r in rows};children={code:[] for code in parents}
    for line in bindings(db,user['tenant_id'],book):
        if not line.active:continue
        definition=line.definition;parent=parents[definition['parent_code']];code='custom:'+line.article_id
        verified=bool(line.verified and line.source_proof==parent['source_proof'])
        complete=bool(verified and line.amount is not None and len(line.source_note)>=3)
        issues=[]
        if line.amount is None:issues.append({'code':'custom_missing','title':'Сумма не заполнена; неизвестное значение не считается нулём','href':'/finance/pnl/manual'})
        if not verified:issues.append({'code':'custom_verification','title':'Перепроверьте сумму и отсутствие повторного учёта: источник или основание могли измениться','href':'/finance/pnl/manual'})
        if not complete:blockers.append({'key':code,'title':definition['name']+': '+issues[0]['title'],'href':'/finance/pnl/manual?month='+month+'#pnl-field-'+code})
        row={'code':code,'label':definition['name'],'group':definition['group'],'sign':definition['sign'],'parent_code':parent['code'],
             'contributing':line.effect=='additional','custom':{**custom_dict(line),'verified':verified,**definition},
             'source_proof':parent['source_proof'],'amount':money(line.amount),'complete':complete,
             'status':'confirmed_zero' if complete and line.amount==0 else 'complete' if complete else 'missing' if line.amount is None else 'partial',
             'issues':issues,'manual':{'mode':'replace','amount':money(line.amount),'source_note':line.source_note,'verified':verified},
             'auto':{'amount':None,'complete':False,'source':'Ручная статья месяца · '+parent['label'],'href':'/finance/pnl/manual','calculation':'Дополнительная сумма, не включённая в основной итог' if line.effect=='additional' else 'В том числе — уже учтено в основной статье; повторно не прибавляется'}}
        children[parent['code']].append(row)
    result=[]
    for parent in rows:
        attached=children[parent['code']];details=[r for r in attached if not r['contributing']]
        if details:
            known=sum((Decimal(r['amount']) for r in details if r['amount'] is not None),Decimal(0))
            remainder=Decimal(parent['amount'])-known if parent['amount'] is not None else None
            parent['breakdown']={'codes':[r['code'] for r in details],'known_amount':money(known),'remainder':money(remainder),'complete':all(r['complete'] for r in details),
                                 'warning':'Расшифровка превышает основную сумму или имеет другой знак. Проверьте состав; прибыль не изменена.' if remainder is not None and (Decimal(parent['amount'])>=0 and remainder<0 or Decimal(parent['amount'])<0 and remainder>0) else None}
        result.extend([parent,*attached])
    return result


def layout(rows,stages):
    """Single ordered contract for every client, also reconstructable for old snapshots."""
    result=[];seen=set()
    for key,_,groups in stages:
        for row in rows:
            if row['group'] in groups and row['code'] not in seen:
                result.append({'kind':'row','code':row['code']});seen.add(row['code'])
        result.append({'kind':'total','code':key})
    return result
