"""Conservative signals from complete loaded facts; observe never mutates tasks."""
from datetime import timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal, ROUND_CEILING
from sqlalchemy import select, update, or_, and_, func
from sqlalchemy.orm import Session
from . import calc_settings
from ..models import SKU, Task, now
from ..workspace_v2_models import WorkspaceSignalRule as Rule
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job
from ..workspace_models import Review
from ..task_transition_models import TaskTransitionFact as Transition
from .marketplace_work import coverage
from .workspace_v2 import metrics, period
from .operations import exception_task, resolve_task
from .audit import log
from .sla import utc
from .team_assignment import owners, pick, lock_team
from .marketplace_data_policy import STOCK_FRESH_MINUTES
from .offer_units import confirmed_factor

CATALOG = {
    'S1':{'name':'Товар заканчивается','role':'buyer','config':{'days':21,'lead_days':0},'priority':'high','days':1},
    'S2':{'name':'Нет остатка на маркетплейсе','role':'logistician','config':{'min_sold':4},'priority':'normal','days':1},
    'S3':{'name':'Падение продаж','role':'marketplace_manager','config':{'drop_percent':30,'min_units':10},'priority':'normal','days':2},
    'S5':{'name':'Дорогая реклама','role':'marketplace_manager','config':{'drr':15,'min_spend':1000},'priority':'normal','days':2},
    'S6':{'name':'Низкая оценка в отзыве','role':'marketplace_manager','config':{'rating':3},'priority':'normal','days':1},
    'S7':{'name':'Падает оценка товара','role':'product_manager','config':{'min_reviews':5},'priority':'normal','days':3},
    'S8':{'name':'Предложение без товара','role':'product_manager','config':{},'priority':'normal','days':3},
    'S9':{'name':'Ошибка в карточке товара','role':'product_manager','config':{},'priority':'normal','days':5},
    'S13':{'name':'Ошибка подключения','role':'admin','config':{},'priority':'high','days':1},
    'S15':{'name':'Вопрос покупателя без ответа','role':'marketplace_manager','config':{'hours':24},'priority':'high','days':1},
    'S16':{'name':'Проблемный запас на Ozon','role':'logistician','config':{},'priority':'normal','days':3},
    'S17':{'name':'Подорожание ухудшило продажи','role':'marketplace_manager','config':{'drop_percent':15},'priority':'normal','days':2},
    'S18':{'name':'Запас на складах WB не продаётся','role':'logistician','config':{},'priority':'normal','days':3},
}

# Each rule's task has its own priority and deadline in working days: a broken
# load or an unanswered question cannot wait, a card's documents can take a
# week. A rule raises the priority of a single case that is worse than usual
# (see the high marks below); the open task follows when the case changes.
# Rule S2: a product selling about one a day or more is high priority.
# Rule S3: a drop of half or more is high priority.
# Rule S7: an average under 4 stars is high priority.

# A task a person closed is not set again at once while the case lasts: after
# «done» the marketplace data needs time to catch up (the rule's own working
# days), after «cancelled» the person decided it is not worth doing (14 days).

# Rule S16: kinds of Ozon stock that need the seller, most urgent first.
STUCK_KINDS=('expiring','return','defect','docs','blocked')
# Rule S17 looks at price rises of the last six weeks.


def validated_config(code, values):
    """Shared bounds for saved configurations and unsaved trials."""
    from fastapi import HTTPException
    definition = CATALOG[code]
    config = {**definition['config'], **values}
    bounds = {'days':(1,365),'lead_days':(0,365),'drop_percent':(1,100),'min_units':(1,10000),'min_sold':(1,10000),'rating':(1,5),'min_reviews':(2,1000),'hours':(1,720),'drr':(1,100),'min_spend':(100,1000000)}
    if set(config) != set(definition['config']) or any(type(v) is not int for v in config.values()):
        raise HTTPException(422, 'Неизвестные параметры правила')
    if any(not bounds[k][0] <= v <= bounds[k][1] for k,v in config.items()):
        raise HTTPException(422, 'Порог вне допустимого диапазона')
    return config


def candidates(db,rule,instant):
    tenant=rule.tenant_id;code=rule.code;active={};known=set()
    if code in ('S1','S2','S3'):
        # Business days are Moscow days, like every report.
        start,end=period(until=utc(instant).astimezone(ZoneInfo('Europe/Moscow')).date())
        skus=list(db.scalars(select(SKU).where(SKU.tenant_id==tenant,SKU.status=='active')))
        values=metrics(db,tenant,[s.id for s in skus],start,end)
        for sku in skus:
            m=values[sku.id]
            if code=='S1':
                if m['days_stock'] is None or not m['unit_factor_confirmed']:continue
                known.add(sku.id);threshold=rule.config['days']+rule.config['lead_days']
                if Decimal(m['days_stock']) < threshold:active[sku.id]=sku.name
        if code=='S3':active,known=drops(db,rule,skus,end)
        if code=='S2':
            # One signal per product and marketplace: Ozon spreads stock over
            # dozens of warehouses, so an empty warehouse alone is normal.
            accounts={a.id:a for a in db.scalars(select(Account).where(Account.tenant_id==tenant))}
            jobs=list(db.scalars(select(Job).where(Job.tenant_id==tenant,Job.kind=='sales',Job.status=='done',Job.since<=end,Job.until>=start)))
            sales={(a,s):q for a,s,q in db.execute(select(Fact.account_id,Fact.external_sku,func.sum(Fact.quantity)).where(Fact.tenant_id==tenant,Fact.kind=='sales',Fact.category=='sale',Fact.day>=start,Fact.day<=end).group_by(Fact.account_id,Fact.external_sku))}
            offer_rows={(o.account_id,o.external_sku):o for o in db.scalars(select(Offer).where(Offer.tenant_id==tenant,Offer.sku_id.is_not(None)))}
            offers={key:o.sku_id for key,o in offer_rows.items()}
            factors={key:confirmed_factor(o) for key,o in offer_rows.items()}
            uncertain=set()
            names={sku.id:sku.name for sku in skus};totals={}
            for a,s,w,q in db.execute(select(Fact.account_id,Fact.external_sku,Fact.warehouse,func.sum(Fact.quantity)).where(Fact.tenant_id==tenant,Fact.kind=='stocks',Fact.updated_at>=instant-timedelta(minutes=STOCK_FRESH_MINUTES),Fact.category.in_(('quantity','available_stock_count'))).group_by(Fact.account_id,Fact.external_sku,Fact.warehouse)):
                if a not in accounts or not coverage([j for j in jobs if j.account_id==a],start,end):continue
                # Earlier versions raised one task per warehouse; mark those
                # references known so the next active run closes them.
                sku_id=offers.get((a,s))
                factor=factors.get((a,s))
                if factor is None:
                    uncertain.add((sku_id,a));continue
                known.add(a+':'+s+':'+(w or ''))
                if sku_id not in names:continue
                stock,sold=totals.get((sku_id,a),(0,0))
                totals[sku_id,a]=(stock+(q or 0)*factor,sold)
            for (a,s),q in sales.items():
                pair=(offers.get((a,s)),a);factor=factors.get((a,s))
                if factor is None:uncertain.add(pair);continue
                if pair in totals:
                    stock,sold=totals[pair];totals[pair]=(stock,sold+(q or 0)*factor)
            # Both marketplaces sell from the seller's own warehouse too (FBS):
            # a product still sold that way this week is not out of stock.
            from .stock_v2 import seller_schemas
            own={}
            for (a,s),units in seller_schemas(db,tenant,accounts,end).items():
                pair=(offers.get((a,s)),a);factor=factors.get((a,s))
                if factor is None:uncertain.add(pair);continue
                if pair[0]:own[pair]=own.get(pair,0)+units['fbs_week']*factor
            for (sku_id,a),(stock,sold) in totals.items():
                if (sku_id,a) in uncertain:continue
                ref=sku_id+':'+a;known.add(ref)
                # Products sold a few times a month are not worth a task.
                if stock==0 and sold>={**CATALOG['S2']['config'],**rule.config}['min_sold'] and not own.get((sku_id,a)):
                    active[ref]=(f'Нет в наличии на {accounts[a].provider.upper()}: {names[sku_id]}. Продано {sold} шт. за 30 дней','high' if sold>=calc_settings.get(db, tenant, 'trends.s2_high', accounts[a].provider) else None)
        if code=='S1':
            # One buyer task for the whole list: the order is assembled on the
            # supply page, not product by product.
            names=sorted(active.values());known={'supply'} if known else set()
            active={'supply':f'Заказать товары: {len(names)} поз. заканчиваются (запас меньше {rule.config["days"]+rule.config["lead_days"]} дн.)'} if names else {}
    elif code=='S6':
        names=dict(db.execute(select(SKU.id,SKU.name).where(SKU.tenant_id==tenant)).all())
        off=switched_off(db,tenant)
        for r in db.scalars(select(Review).where(Review.tenant_id==tenant)):
            known.add(r.id)
            if r.sku_id in off:continue
            if r.rating<=rule.config['rating'] and r.status not in ('answered','published','closed'):
                product=names.get(r.sku_id,'товар не связан')
                active[r.id]=(('Безопасность продукта! ' if r.safety_flag else '')+f'Ответить на отзыв {r.rating}★ {r.channel} · {product}: {r.text[:90]}','high' if r.safety_flag or r.rating<=2 else None)
    elif code=='S5':
        # A week of WB ads: spend above the floor and a high ДРР or no orders.
        from .ads_v2 import overview
        config={**CATALOG['S5']['config'],**rule.config}
        for p in overview(db,{'tenant_id':tenant,'roles':[],'id':'system:workspace-signals'})['items']:
            ref=p['id'] or 'wb:'+','.join(p['nm_ids'])
            known.add(ref)
            if Decimal(p['spend'])<config['min_spend']:continue
            why='заказов с рекламы нет' if not p['orders'] else f'ДРР {p["drr"].replace(".",",")} %' if p['drr'] and Decimal(p['drr'])>=config['drr'] else 'продаж за неделю нет' if not p['drr'] else None
            if why:active[ref]=f'Реклама WB · {p["name"]}: {p["spend"]} ₽ за неделю, {why}'
    elif code=='S15':
        # WB questions waiting longer than the threshold; answered ones close the task.
        from .questions_v2 import overview
        hours={**CATALOG['S15']['config'],**rule.config}['hours']
        data=overview(db,{'tenant_id':tenant,'roles':[],'id':'system:workspace-signals'})
        for q in data['waiting']:
            known.add(q['id'])
            if q['hours'] is not None and q['hours']>=hours:
                active[q['id']]=f'Ответить на вопрос WB · {q["name"]}: {q["text"][:100]}'
        # Answered and closed questions are known too, so their tasks close.
        known.update(db.scalars(select(Fact.source_id).where(Fact.tenant_id==tenant,Fact.kind=='questions')))
    elif code=='S16':
        # Ozon stock that needs the seller: expiring, waiting to be taken back,
        # defective, waiting for documents or not on sale. Under 5 units is noise;
        # surplus and «other» need no action. Closes only on fresh stock data.
        from .stuck_v2 import report, KINDS, main_kind
        data=report(db,{'tenant_id':tenant,'roles':[],'id':'system:workspace-signals'})
        names={k:n for k,_,n,_ in KINDS};advice={k:a for k,_,_,a in KINDS}
        fresh=data['updated_at'] is not None and utc(data['updated_at'])>=utc(instant)-timedelta(minutes=STOCK_FRESH_MINUTES)
        if fresh:known.update(db.scalars(select(Offer.sku_id).join(Account,Account.id==Offer.account_id).where(Offer.tenant_id==tenant,Offer.sku_id.is_not(None),Account.provider=='ozon')))
        unknown={o.sku_id for o in db.scalars(select(Offer).join(Account,Account.id==Offer.account_id).where(Offer.tenant_id==tenant,Offer.sku_id.is_not(None),Account.provider=='ozon')) if confirmed_factor(o) is None}
        known.difference_update(unknown)
        for p in data['items']:
            if not p.get('quantity_complete', True):continue
            kinds={k:u for k,u in p['kinds'].items() if k in STUCK_KINDS}
            if not fresh or sum(kinds.values())<calc_settings.get(db, tenant, 'trends.stuck_min', 'ozon'):continue
            parts=', '.join(f'{names[k].lower()} — {u} шт.' for k,u in sorted(kinds.items(),key=lambda x:STUCK_KINDS.index(x[0])))
            active[p['id']]=(f'Проблемный запас Ozon: {p["name"]}. {parts[0].upper()+parts[1:]} {advice[main_kind(kinds)]}','high' if 'expiring' in kinds else None)
    elif code=='S17':
        # A price rise in the last six weeks that buyers saw (their price up 2 % or
        # more) after which the product's revenue fell behind its marketplace's by
        # the threshold or more (price_effect_v2).
        from .price_effect_v2 import report
        from .marketplace_reports import today as moscow_today
        from .sales_settlement import cutoff, cutoffs
        drop={**CATALOG['S17']['config'],**rule.config}['drop_percent']
        providers={a.provider for a in db.scalars(select(Account).where(Account.tenant_id==tenant))}
        known.update(f'{s}:{p}' for s in db.scalars(select(SKU.id).where(SKU.tenant_id==tenant)) for p in providers)
        today = moscow_today()
        limits = cutoffs(db, tenant, today)
        end = min([today-timedelta(days=1), *(cutoff(limits, provider) for provider in providers)])
        for m in report(db,{'tenant_id':tenant,'roles':[],'id':'system:workspace-signals'}, until=end)['items']:
            price_weeks = calc_settings.get(db, tenant, 'trends.price_weeks', m['provider'])
            since = str(moscow_today()-timedelta(weeks=price_weeks))
            if m['week']<since or m['price_change']<=0 or m['versus_market'] is None or m['versus_market']>-drop:continue
            # Buyers did not see the rise (the marketplace's discount absorbed it): the price is not the cause.
            if m['buyer_change'] is not None and m['buyer_change']<calc_settings.get(db, tenant, 'trends.price_buyer_change', m['provider']):continue
            ref=f'{m["id"]}:{m["provider"]}'
            if ref in active:continue
            ru=lambda v:f'{abs(v):g}'.replace('.',',')
            sign=lambda v:('−' if v<0 else '+' if v>0 else '')+ru(v)
            active[ref]=(f'Цена {m["channel"]} · {m["name"]}: подняли на {ru(m["price_change"])} % ({m["price_before"]} → {m["price_after"]} ₽), '
                         f'выручка за 2 недели {sign(m["revenue_change"])} % при {sign(m["market_change"])} % у площадки. Проверьте цену')
    elif code=='S18':
        # One task for all WB cards whose stock in WB warehouses barely sells from
        # there while they sell from the seller's warehouse (wb_stock_v2), like S1.
        # It is set and closed only on fresh WB stock data.
        from .wb_stock_v2 import report
        data=report(db,{'tenant_id':tenant,'roles':[],'id':'system:workspace-signals'})
        if data.get('quantity_complete', True) and data['updated_at'] is not None and utc(data['updated_at'])>=utc(instant)-timedelta(minutes=STOCK_FRESH_MINUTES):
            known.add('wb-stock');t=data['totals']
            if t['stuck']:active['wb-stock']=f'Разобрать запас на складах WB: {t["stuck"]} карт., {t["stuck_units"]} шт. лежат, а продажи идут со своего склада. Проверьте в кабинете WB, где лежит товар и доступен ли он к продаже'
    elif code=='S7':
        # Product rating for 30 days against the 60 before, from review_insights_v2.
        from .review_insights_v2 import overview, THEMES
        titles={c:t for c,t,_ in THEMES}
        data=overview(db,{'tenant_id':tenant},min_reviews={**CATALOG['S7']['config'],**rule.config}['min_reviews'])
        recent_days = calc_settings.get(db, tenant, 'feedback.recent_days')
        high_rating = calc_settings.get(db, tenant, 'trends.s7_high')
        for p in data['products']:
            known.add(p['id'])
            if not p['falling']:continue
            top=sorted(((n,c) for c,n in p['themes'].items() if c in titles),reverse=True)[:2]
            why=('Жалобы: '+', '.join(f'{titles[c].lower()} — {n}' for n,c in top)) if top else 'Явной жалобы нет — прочитайте отзывы'
            active[p['id']]=(f'Падает оценка: {p["name"]}. {p["average"].replace(".",",")} ★ за {recent_days} дней, было {p["before"].replace(".",",")} ({p["reviews"]} отз.). {why}','high' if Decimal(p['average'])<high_rating else None)
    elif code=='S9':
        # Compliance problems always; missing photos or description only on cards that sell.
        from .content_v2 import audit
        always={'documents','declaration_expired','dimensions'}
        always.add('moderation')
        grouped={}
        cards=audit(db,{'tenant_id':tenant,'roles':[],'id':'system:workspace-signals'})['items']
        from collections import Counter
        legacy_counts=Counter(card.get('legacy_ref') for card in cards)
        for card in cards:
            known.add(card['ref'])
            if card.get('legacy_ref') and legacy_counts[card['legacy_ref']]==1:known.add(card['legacy_ref'])
            errors=[i for i in card['issues'] if i['level']=='error' and (i['code'] in always or card['units_week'])]
            for error in errors:
                ref='issue:'+card['provider']+':'+error['code']
                group=grouped.setdefault(ref,{'title':error['title'],'items':[]})
                account=f' · {card["account"]}' if card.get('account') else ''
                group['items'].append({'ref':card['ref'],'label':f'{card["provider"].upper()} {card["external_id"]}{account} · {card["name"]}: '+error['title']+(f' ({error["detail"]})' if error['detail'] else ''),'href':'/products/content'})
        active={ref:{'title':f'Исправить карточки: {group["title"]} · {len(group["items"])}','priority':'normal','group':group} for ref,group in grouped.items()}
    elif code=='S8':
        accounts_by_id={a.id:a for a in db.scalars(select(Account).where(Account.tenant_id==tenant))}
        for o in db.scalars(select(Offer).where(Offer.tenant_id==tenant)):
            known.add(o.id)
            if not o.sku_id:
                provider=accounts_by_id[o.account_id].provider.upper() if o.account_id in accounts_by_id else ''
                active[o.id]=f'Сопоставить товар {provider}: {o.name or o.article or o.external_sku}'
    elif code=='S13':
        from .sync_noise import candidates as sync_candidates
        active,known=sync_candidates(db,tenant,instant)
    if code in ('S5','S7','S16','S17'):
        # Paused and archived products get no automatic tasks; their open ones close.
        off=switched_off(db,tenant)
        if off:active={k:v for k,v in active.items() if str(k).split(':')[0] not in off}
    return active,known


def switched_off(db,tenant):
    from .sku_lifecycle import OFF
    return set(db.scalars(select(SKU.id).where(SKU.tenant_id==tenant,SKU.status.in_(OFF))))


def weekly_end(db, tenant, today, providers):
    from .sales_settlement import cutoff, cutoffs
    limits = cutoffs(db, tenant, today)
    return min(today-timedelta(days=1), *(cutoff(limits, provider) for provider in providers)) if providers else today-timedelta(days=1)


def weekly_changes(db,tenant,skus,today):
    """Last 7 complete days against the weekly average of the 3 weeks before.

    Marketplaces where the product is out of stock now are left out of the
    comparison (their cause is the stock-out). Returns one entry per product
    with loaded sales: {'before','after','channels':[(provider,before,after)],
    'all_empty'}.
    """
    accounts={a.id:a for a in db.scalars(select(Account).where(Account.tenant_id==tenant))}
    end = weekly_end(db, tenant, today, [account.provider for account in accounts.values()])
    start=end-timedelta(days=27);split=end-timedelta(days=6)
    jobs=list(db.scalars(select(Job).where(Job.tenant_id==tenant,Job.kind=='sales',Job.status=='done',Job.since<=end,Job.until>=start)))
    ready={a for a in accounts if coverage([j for j in jobs if j.account_id==a],start,end)}
    names={s.id:s.name for s in skus}
    linked=and_(Offer.tenant_id==Fact.tenant_id,Offer.account_id==Fact.account_id,Offer.external_sku==Fact.external_sku)
    units={}
    # Reuse the same bound expression: PostgreSQL requires the SELECT and
    # GROUP BY expressions to share the same parameter identity.
    recent_period=Fact.day>=split
    uncertain=set()
    for sku_id,account,recent,factor,confirmed,quantity in db.execute(select(Offer.sku_id,Fact.account_id,recent_period,
            Offer.unit_factor,Offer.confirmed_by,func.sum(Fact.quantity)).join(Offer,linked).where(
            Fact.tenant_id==tenant,Fact.kind=='sales',Fact.category=='sale',Fact.day>=start,Fact.day<=end,
            Offer.sku_id.in_(names)).group_by(Offer.sku_id,Fact.account_id,recent_period,Offer.unit_factor,Offer.confirmed_by)):
        if factor is None or factor<=0 or not confirmed:
            uncertain.add(sku_id);continue
        units.setdefault((sku_id,account),[0,0])[1 if recent else 0]+=(quantity or 0)*factor
    empty=set()
    for sku_id,account,quantity in db.execute(select(Offer.sku_id,Fact.account_id,func.sum(Fact.quantity)).join(Offer,linked).where(
            Fact.tenant_id==tenant,Fact.kind=='stocks',Fact.category.in_(('quantity','available_stock_count')),Fact.updated_at>=now()-timedelta(minutes=STOCK_FRESH_MINUTES),Offer.sku_id.in_(names)).group_by(Offer.sku_id,Fact.account_id)):
        if not quantity:empty.add((sku_id,account))
    result={}
    for sku_id in names:
        if sku_id in uncertain:continue
        loaded=[(a,u) for (s,a),u in units.items() if s==sku_id and a in ready]
        if not loaded:continue
        channels=[(accounts[a].provider,Decimal(u[0])/3,u[1]) for a,u in loaded if (sku_id,a) not in empty]
        result[sku_id]={'before':sum((c[1] for c in channels),Decimal(0)),'after':sum(c[2] for c in channels),
                        'channels':sorted(channels),'all_empty':not channels,'since':split,'until':end}
    return result


def drops(db,rule,skus,today):
    """Rule S3. Low-volume products are skipped as noise; a product out of
    stock everywhere is known (rule S2 owns that cause) and never a drop.
    An open task closes only when the drop is under half the threshold: a
    week of sales swinging around the threshold must not set and close a
    task day after day."""
    drop=rule.config['drop_percent'];minimum=rule.config.get('min_units',10)
    names={s.id:s.name for s in skus}
    active,known,found={},set(),{}
    for sku_id,change in weekly_changes(db,rule.tenant_id,skus,today).items():
        before,after=change['before'],change['after']
        # Between half the threshold and the threshold: not new, not over either.
        held=not change['all_empty'] and before>=minimum and Decimal(after)*200<=before*(200-drop)
        if change['all_empty'] or before<minimum or Decimal(after)*100>before*(100-drop):
            if not held:known.add(sku_id)
            continue
        known.add(sku_id)
        percent=int((before-after)*100/before)
        parts=[f'{p.upper()} {a} вместо {round(b)}' for p,b,a in change['channels'] if b]
        found[sku_id]=(percent,after,before,parts,[{'provider':p,'before':b,'after':a} for p,b,a in change['channels']])
    from .causes_v2 import drop_causes
    causes=drop_causes(db,{'tenant_id':rule.tenant_id,'roles':[],'id':'system:workspace-signals'},[{'id':k,'channels':v[4]} for k,v in found.items()])
    for sku_id,(percent,after,before,parts,_) in found.items():
        hint=('Возможно: '+'; '.join(causes.get(sku_id))) if causes.get(sku_id) else 'Явной причины в данных нет — проверьте рекламу и позиции в поиске'
        active[sku_id]=(f'Продажи упали на {percent} %: {names[sku_id]}. За неделю {after} шт., обычно {round(before)} ({", ".join(parts)}). {hint}','high' if percent>=calc_settings.get(db, rule.tenant_id, 'trends.s3_high') else None)
    return active,known


SOURCES={'S8':'marketplace_mapping','S13':'marketplace_sync'}


def source_of(code):
    return SOURCES.get(code,'v2.'+code.lower())


def urgency(code,value):
    """(title, priority) of a candidate: the rule's own priority unless the case is marked high."""
    title,priority=(value['title'],value.get('priority')) if isinstance(value,dict) else value if isinstance(value,tuple) else (value,None)
    return title[:200],priority or CATALOG[code].get('priority','high')


def quiet(db,tenant,source,days,instant):
    """References whose last task a person closed recently: {ref: until}."""
    out={}
    quiet_cancelled = calc_settings.get(db, tenant, 'trends.quiet_cancelled')
    since=utc(instant)-timedelta(days=max(quiet_cancelled,days))
    for ref,status,at in db.execute(select(Task.object_ref,Transition.to_status,Transition.event_at).join(Transition,and_(Transition.task_id==Task.id,Transition.tenant_id==Task.tenant_id)).where(
            Task.tenant_id==tenant,Task.source==source,Transition.to_status.in_(('done','cancelled')),Transition.mode.not_in(('domain_condition','rule')),Transition.event_at>=since)):
        until=utc(at)+timedelta(days=quiet_cancelled if status=='cancelled' else max(1,days))
        if until>utc(instant) and until>out.get(ref,until-timedelta(seconds=1)):out[ref]=until
    return out


def run(db,rule,instant=None):
    instant=instant or now();active,known=candidates(db,rule,instant)
    labels={ref:value.get('title','') if isinstance(value,dict) else value[0] if isinstance(value,tuple) else value for ref,value in active.items()}
    cases=sum(len(value['group']['items']) if isinstance(value,dict) and value.get('group') else 1 for value in active.values())
    payloads={ref:value['group'] for ref,value in active.items() if isinstance(value,dict) and value.get('group')}
    active={ref:urgency(rule.code,value) for ref,value in active.items()}
    created=closed=raised=held=assigned=pending=0;source=source_of(rule.code);groups={}
    if rule.mode=='active':
        lock_team(db, rule.tenant_id)
        tasks=list(db.scalars(select(Task).where(Task.tenant_id==rule.tenant_id,Task.source==source,Task.status.not_in(('done','cancelled'))).order_by(Task.id).with_for_update().execution_options(populate_existing=True)))
        existing={t.object_ref for t in tasks}
        if rule.code=='S9':
            for task in tasks:
                previous=(task.sla_snapshot or {}).get('signal_group')
                if not previous:continue
                current=payloads.get(task.object_ref,{'title':previous['title'],'items':[]})
                refs={row['ref'] for row in current['items']}
                unseen=[{**row,'observed':False} for row in previous['items'] if row['ref'] not in known and row['ref'] not in refs]
                if unseen:
                    current={**current,'items':current['items']+unseen};payloads[task.object_ref]=current
                    active[task.object_ref]=(f'Исправить карточки: {current["title"]} · {len(current["items"])}','normal')
        from .signal_noise import stabilize, aggregate
        old_members={row['ref'] for task in tasks for row in (task.sla_snapshot or {}).get('signal_group',{}).get('items',[])}
        active,known,pending=stabilize(rule,active,known,existing|old_members,instant)
        active,known,groups,_=aggregate(rule,active,known,tasks,instant,labels)
        groups={**payloads,**groups}
        protected={task.object_ref:task for task in tasks if task.status!='open' or any(i.get('done') for i in task.checklist or [])}
        for group in groups.values():
            for row in group['items']:
                if row['ref'] in protected:
                    row['href']='/tasks/'+protected[row['ref']].id
                    if not row['label'].startswith('Уже в работе: '):row['label']='Уже в работе: '+row['label']
        days=CATALOG[rule.code].get('days',1)
        hold=quiet(db,rule.tenant_id,source,days,instant) if active.keys()-existing else {}
        if rule.code=='S3':
            for ref in active.keys()-existing:
                if db.scalar(select(Task.id).join(Transition,and_(Transition.task_id==Task.id,Transition.tenant_id==Task.tenant_id)).where(Task.tenant_id==rule.tenant_id,Task.source==source,or_(Task.object_ref==ref,Task.sla_snapshot['signal_group']['week'].as_string()==ref.removeprefix('week:')),Transition.to_status.in_(('done','cancelled')),Transition.mode=='manual').limit(1)):
                    hold[ref]=instant
        people,load=owners(db,rule.tenant_id)
        from .role_policies import stored
        role_bases={code:row['base_role'] for code,row in stored(db,rule.tenant_id).items() if not row['archived']}
        fixed = next((p.id for p in people if p.id == rule.assignee_id and CATALOG[rule.code]['role'] in {role_bases.get(code,code) for code in (p.roles or [])}), None)
        def choose(role):
            return fixed or pick(people,load,role,role_bases)
        materialized={t.object_ref:t for t in tasks}
        # Open tasks nobody has taken go to an employee with the role, once there is one.
        for task in tasks:
            if task.assignee_id is None and people and (person:=choose(task.role)):
                task.assignee_id=person;task.version+=1;assigned+=1
                from .personal_notifications import assigned as notify
                notify(db,task)
        for ref,(title,priority) in active.items():
            if ref not in existing:
                if ref in hold:held+=1;continue
                task=exception_task(db,rule.tenant_id,source,ref,title,CATALOG[rule.code]['role'],priority,days);created+=1
                if people and (person:=choose(task.role)):
                    task.assignee_id=person;assigned+=1
                    from .personal_notifications import assigned as notify
                    notify(db,task)
                if ref in groups:task.sla_snapshot={**(task.sla_snapshot or {}),'signal_group':groups[ref]}
                materialized[ref]=task
                continue
            else:
                # Keep counts and the priority of an open task current.
                for task in tasks:
                    if task.object_ref!=ref or (task.title,task.priority)==(title,priority):continue
                    raised+=task.priority!='high' and priority=='high'
                    task.title=title;task.priority=priority;task.version+=1
            if ref in groups:
                task=materialized[ref]
                if (task.sla_snapshot or {}).get('signal_group')!=groups[ref]:
                    task.sla_snapshot={**(task.sla_snapshot or {}),'signal_group':groups[ref]};task.version+=1
        # Keep the history of idle individual tasks and link them to the new
        # aggregate. Work already in progress or checked off is left intact.
        for ref,group in groups.items():
            represented={row['ref'] for row in group['items']}
            for task in tasks:
                if task.object_ref not in represented:continue
                known.discard(task.object_ref)
                target=materialized.get(ref)
                if target is None or task.id==target.id or task.status!='open' or any(i.get('done') for i in task.checklist or []):continue
                if utc(task.due_at)<utc(target.due_at):
                    before=utc(target.due_at).date().isoformat();target.due_at=utc(task.due_at);target.version+=1
                    log(db,{'id':'system:workspace-signals','tenant_id':rule.tenant_id},'task.due_changed',{'id':target.id,'before':before,'after':utc(target.due_at).date().isoformat(),'basis':'signal_grouping'})
                from .task_transitions import change_status
                task.sla_snapshot={**(task.sla_snapshot or {}),'grouped_into':target.id}
                change_status(db,task,task.version,'cancelled',mode='rule',source_kind='signal_grouping')
                log(db,{'id':'system:workspace-signals','tenant_id':rule.tenant_id},'task.grouped',{'id':task.id,'target_id':target.id})
                closed+=1
        for ref in existing-active.keys():
            if ref in known:resolve_task(db,rule.tenant_id,source,ref);closed+=1
    result={'signals':cases,'actionable':len(active),'created':created,'closed':closed,'raised':raised,'held':held+pending,'pending':pending,'groups':len(groups),'assigned':assigned,'external_writes':0,'mode':rule.mode}
    rule.last_run_at=instant;rule.last_result=result
    log(db,{'id':'system:workspace-signals','tenant_id':rule.tenant_id},'workspace.signals_evaluated',{'code':rule.code,**result})
    return result


def retune(db,tenant):
    """Deadlines of open rule tasks by each rule's working days, counted from
    when the task was set; the next run of each rule sets the priority."""
    from .sla import deadline_for_task, workday_minutes
    days={source_of(code):d.get('days',1) for code,d in CATALOG.items()};changed=0
    for task in db.scalars(select(Task).where(Task.tenant_id==tenant,Task.source.in_(days),Task.status.not_in(('done','cancelled')))):
        due,snapshot=deadline_for_task(db,tenant,task.created_at,days[task.source]*workday_minutes(db,tenant))
        if task.due_at is not None and utc(task.due_at)==utc(due):continue
        task.due_at=due;task.sla_snapshot={**snapshot,**{k:v for k,v in (task.sla_snapshot or {}).items() if k in ('signal_group','grouped_into','platform')}};task.version+=1;changed+=1
    log(db,{'id':'system:workspace-signals','tenant_id':tenant},'workspace.tasks_retuned',{'changed':changed})
    return changed


def tick(engine,instant=None):
    instant=instant or now();cutoff=instant-timedelta(minutes=30);processed=0
    with Session(engine) as db:
        ids=list(db.scalars(select(Rule.id).where(Rule.mode!='disabled',or_(Rule.last_run_at.is_(None),Rule.last_run_at<=cutoff)).limit(100)))
    for id in ids:
        with Session(engine) as db:
            if engine.dialect.name=='sqlite':db.execute(update(Rule).where(False).values(version=Rule.version))
            rule=db.scalar(select(Rule).where(Rule.id==id).with_for_update(skip_locked=True))
            if not rule or rule.mode=='disabled' or rule.last_run_at and utc(rule.last_run_at)>utc(cutoff):continue
            run(db,rule,instant);db.commit();processed+=1
    return {'processed':processed,'external_writes':0}
