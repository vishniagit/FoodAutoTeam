from collections import defaultdict
from decimal import Decimal
from .operations import money


def build_pnl(lines, skus, articles_catalog):
    groups=defaultdict(lambda:{'articles':defaultdict(Decimal),'sales':0,'returns':0,'cost_recorded':False})
    unresolved=[];overhead=[]
    for line in lines:
        if line.article not in articles_catalog:
            unresolved.append({'id':line.id,'article':line.article,'amount':str(line.amount),'reason':'Неизвестная статья'});continue
        if line.sku_id and line.sku_id not in skus:
            unresolved.append({'id':line.id,'article':line.article,'amount':str(line.amount),'reason':'SKU отсутствует в организации'});continue
        if not line.sku_id:
            if line.article in {'storage','ads','other'}:overhead.append(line)
            else:unresolved.append({'id':line.id,'article':line.article,'amount':str(line.amount),'reason':'Не указан SKU'})
            continue
        group=groups[(line.sku_id,line.channel,line.account,line.day)]
        group['articles'][line.article]+=line.amount
        if line.article=='revenue':group['sales']+=line.quantity
        if line.article=='returns':group['returns']+=line.quantity
        if line.article=='cost':group['cost_recorded']=True
    for line in overhead:
        candidates=sorted(key for key,g in groups.items() if key[1:]==(line.channel,line.account,line.day) and g['articles']['revenue']>0)
        total_revenue=sum((groups[k]['articles']['revenue'] for k in candidates),Decimal(0))
        if not total_revenue:
            unresolved.append({'id':line.id,'article':line.article,'amount':str(line.amount),'reason':'Нет выручки для распределения'});continue
        remainder=line.amount
        for i,key in enumerate(candidates):
            amount=remainder if i==len(candidates)-1 else money(line.amount*groups[key]['articles']['revenue']/total_revenue)
            remainder-=amount;groups[key]['articles'][line.article]+=amount
    result=[]
    for (sku_id,channel,account,day),g in sorted(groups.items(),key=lambda item:str(item[0])):
        articles=g['articles'];revenue=articles['revenue']+articles['returns'];profit=sum(articles.values(),Decimal(0));units=g['sales']-g['returns']
        result.append({'sku_id':sku_id,'code':skus[sku_id].code,'name':skus[sku_id].name,'channel':channel,'account':account,'day':day,
            'sales':g['sales'],'returns':g['returns'],'articles':{k:str(money(v)) for k,v in articles.items()},
            'revenue':str(money(revenue)),'profit':str(money(profit)),'margin_pct':str(money(profit/revenue*100)) if revenue>0 else None,
            'profit_per_unit':str(money(profit/units)) if units>0 else None,'cost_recorded':g['cost_recorded']})
    totals={key:str(money(sum((Decimal(row[key]) for row in result),Decimal(0)))) for key in ('revenue','profit')}
    return {'rows':result,'totals':totals,'unmatched':unresolved,'complete':bool(result) and not unresolved and all(r['cost_recorded'] for r in result),
        'allocation':'Расходы аккаунта без SKU: пропорционально выручке за тот же день'}


def build_sales(days,skus):
    rows=[];invalid=[]
    for row in sorted(days,key=lambda r:(r.day,r.channel,r.account,r.sku_id)):
        if row.sku_id not in skus:invalid.append({'id':row.id,'reason':'SKU отсутствует в организации'});continue
        rows.append({'sku_id':row.sku_id,'code':skus[row.sku_id].code,'day':str(row.day),'channel':row.channel,'account':row.account,
            'units':row.units,'stock':row.stock,'out_of_stock':row.stock<=0,'revenue':str(row.revenue),'ad_spend':str(row.ad_spend),
            'drr_pct':str(money(row.ad_spend/row.revenue*100)) if row.revenue>0 else None,'clicks':row.clicks})
    return {'rows':rows,'unmatched':invalid,'complete':bool(rows) and not invalid,
        'totals':{'units':sum(r['units'] for r in rows),'revenue':str(money(sum((Decimal(r['revenue']) for r in rows),Decimal(0)))),
            'ad_spend':str(money(sum((Decimal(r['ad_spend']) for r in rows),Decimal(0))))},
        'limitations':['Число строк истории не доказывает полноту всех дней и кабинетов','Рекламные суммы — из ручной истории продаж']}


def build_procurement(orders,receipts,skus,suppliers):
    rows=[];invalid=[]
    orders_by_id={row.id:row for row in orders}
    for row in orders:
        if row.sku_id not in skus or row.supplier_id not in suppliers:
            invalid.append({'id':row.id,'reason':'Товар или поставщик отсутствует в организации'});continue
        lots=[r for r in receipts if r.order_id==row.id]
        rows.append({'order_id':row.id,'code':skus[row.sku_id].code,'supplier':suppliers[row.supplier_id].name,
            'quantity':row.quantity,'status':row.status,'expected_on':str(row.expected_on),'received':sum(r.received for r in lots),
            'defective':sum(r.defective for r in lots),'remaining':sum(r.remaining for r in lots),
            'quarantined_remaining':sum(r.remaining for r in lots if r.quarantined),'order_version':row.version})
    for row in receipts:
        if row.order_id not in orders_by_id:invalid.append({'id':row.id,'reason':'Заказ партии отсутствует в организации'})
    return {'rows':rows,'unmatched':invalid,'complete':bool(rows) and not invalid,
        'totals':{'orders':len(rows),'ordered_units':sum(r['quantity'] for r in rows),'received_units':sum(r['received'] for r in rows),
            'defective_units':sum(r['defective'] for r in rows)},
        'limitations':['Период закупок выбран по плановой дате заказа','Без денежных полей','Остаток отражает физические партии, карантин показан отдельно']}
