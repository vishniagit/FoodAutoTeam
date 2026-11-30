"""Marketplace capture scenarios using synthetic source responses."""
import asyncio
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Task, now
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplaceOffer as Offer, MarketplaceFact as Fact
from apps.api.services import marketplace_work as service
from apps.api.connectors.marketplace_work import fetch_page, request_interval
from apps.api.connectors.http import ResponseError
from test_api import client, login
from test_marketplace_work import DAY, setup, capture, due, wb, finish, FakeClient


def feedback(identity,rating,text='Вкусно',answer=None,nm=123):
    return {'id':identity,'productValuation':rating,'text':text,'pros':'','cons':'','createdDate':str(DAY)+'T09:00:00Z','userName':'Покупатель','state':'none',
            'answer':{'text':answer} if answer else None,'productDetails':{'nmId':nm,'supplierArticle':'ST-001','productName':'Synthetic product'}}


def test_wb_reviews_unanswered_first_then_answered_since_window():
    source=FakeClient({'data':{'feedbacks':[feedback('f1',5)]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','reviews',DAY,DAY,{},client=source))
    assert not done and cursor=={'answered':True,'skip':0} and source.calls[0]==('/api/v1/feedbacks',{'isAnswered':'false','take':1000,'skip':0,'order':'dateDesc'})
    rows,cursor,done=asyncio.run(fetch_page('wb','reviews',DAY,DAY,cursor,client=source))
    assert done and source.calls[1][1]['isAnswered']=='true' and source.calls[1][1]['dateFrom']==1791590400
    with pytest.raises(ResponseError):asyncio.run(fetch_page('wb','reviews',DAY,DAY,{},client=FakeClient({'data':{}})))


def test_reviews_capture_escalates_safety_and_drops_buyer_name(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    rows=[feedback('f1',1,'Отравился после зефира'),feedback('f2',2,'Сухой'),feedback('f3',5,'Отлично',answer='Спасибо!'),feedback('f2',2,'Сухой'),{**feedback('f4',5,''),'state':'wbRu'}]
    finish(capture(client,accounts['wb'],'reviews'),rows)
    from apps.api.workspace_models import Review
    with Session(app.state.engine) as db:
        reviews={r.source_id:r for r in db.scalars(select(Review).where(Review.channel=='WB'))}
        assert reviews['f1'].status=='escalated' and reviews['f1'].safety_flag and reviews['f2'].status=='new' and reviews['f3'].status=='answered'
        # Published by WB without waiting for the seller: nothing to answer.
        assert reviews['f4'].status=='published'
        facts=list(db.scalars(select(Fact).where(Fact.kind=='reviews')))
        assert len(facts)==4 and all('userName' not in f.raw for f in facts) and {f.quantity for f in facts}=={1,2,5}
    data=client.get('/v2/sales/reviews').json()
    assert [r['rating'] for r in data['open']]==[1,2] and data['open'][0]['safety_flag'] and data['summary']['safety_open']==1
    assert data['answered'][0]['answer']=='Спасибо!'
    finish(capture(client,accounts['wb'],'reviews'),[feedback('f2',2,'Сухой',answer='Учтём')])
    with Session(app.state.engine) as db:assert db.scalar(select(Review).where(Review.source_id=='f2')).status=='answered'


def test_price_pages_for_both_marketplaces():
    source=FakeClient({'data':{'listGoods':[{'nmID':1,'sizes':[{'price':200,'discountedPrice':100}]}]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','prices',DAY,DAY,{},client=source))
    assert done and cursor=={'offset':1} and source.calls[0]==('/api/v2/list/goods/filter',{'limit':1000,'offset':0})
    source=FakeClient({'items':[{'offer_id':'A'}]*1000,'cursor':'next'})
    rows,cursor,done=asyncio.run(fetch_page('ozon','prices',DAY,DAY,{},client=source))
    assert not done and cursor=={'cursor':'next'} and source.calls[0][1]=={'filter':{'visibility':'ALL'},'limit':1000,'cursor':''}
    with pytest.raises(ResponseError):asyncio.run(fetch_page('ozon','prices',DAY,DAY,cursor,client=source))


def test_prices_capture_is_a_snapshot_per_offer(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    with Session(app.state.engine) as db:
        for sku,article in (('111','ART-1'),('112','ART-1')):db.add(Offer(tenant_id='demo',account_id=accounts['ozon']['id'],external_sku=sku,article=article))
        db.commit()
    ozon=lambda article,price:{'offer_id':article,'product_id':9,'price':{'price':price,'marketing_seller_price':price-10,'old_price':price*2},
        'commissions':{'sales_percent_fbo':40},'price_indexes':{'color_index':'RED'},'marketing_actions':{'actions':[]}}
    finish(capture(client,accounts['ozon'],'prices'),[ozon('ART-1',500),ozon('NEW',300)])
    with Session(app.state.engine) as db:
        facts={f.external_sku:f for f in db.scalars(select(Fact).where(Fact.kind=='prices'))}
        # One Ozon article sold under two Ozon SKUs: both get the price.
        assert set(facts)=={'111','112','product:9'} and facts['111'].amount==Decimal(490)
    finish(capture(client,accounts['ozon'],'prices'),[ozon('ART-1',600)])
    with Session(app.state.engine) as db:
        assert {f.external_sku:f.amount for f in db.scalars(select(Fact).where(Fact.kind=='prices'))}=={'111':Decimal(590),'112':Decimal(590)}
    finish(capture(client,accounts['wb'],'prices'),[{'nmID':123,'discount':50,'sizes':[{'price':1000,'discountedPrice':500}]}])
    with Session(app.state.engine) as db:
        assert db.scalar(select(Fact.amount).where(Fact.kind=='prices',Fact.external_sku=='123'))==Decimal(500)
    with pytest.raises(AssertionError):finish(capture(client,accounts['wb'],'prices'),[{'nmID':124,'sizes':[]}])


def test_review_answer_suggestions_templates_and_answered_mark(client,monkeypatch):
    from apps.api.services.review_replies_v2 import topic
    assert topic(4,'Упаковки обе лопнули',False)=='damaged' and topic(4,'Подскажите, там полбанки должно быть?',False)=='question'
    assert topic(3,'Твердовата, липнет к зубам',False)=='taste' and topic(5,'Без текста',False)=='positive_short' and topic(1,'',True)=='safety'
    accounts=setup(client,monkeypatch)
    finish(capture(client,accounts['wb'],'reviews'),[feedback('f1',5,'Вкусно'),feedback('f2',2,'Упаковка порвана'),feedback('f3',5,'Отлично',answer='Спасибо!')])
    data=client.get('/v2/sales/reviews').json()
    open_={r['text']:r for r in data['open']}
    assert open_['Упаковка порвана']['suggestion']['template']=='damaged' and open_['Вкусно']['suggestion']['template']=='positive'
    assert all('suggestion' not in r for r in data['answered'])
    templates={t['code']:t for t in client.get('/v2/sales/review-templates').json()['items']}
    assert templates["positive"]["version"]==0 and len(templates)==11
    body={'version':0,'title':'Спасибо','text':'Здравствуйте! Спасибо за {товар}!','active':True}
    saved=client.put('/v2/sales/review-templates/positive',json=body).json();assert saved['version']==1
    assert client.put('/v2/sales/review-templates/positive',json=body).status_code==409
    assert client.put('/v2/sales/review-templates/unknown',json=body).status_code==404
    review=next(r for r in client.get('/v2/sales/reviews').json()['open'] if r['text']=='Вкусно')
    assert review['suggestion']['text']=='Здравствуйте! Спасибо за Synthetic product!'
    r=client.post('/v2/sales/reviews/'+review['id']+'/answered',json={'version':review['version'],'text':'Спасибо! Пишите test@example.com'})
    assert r.status_code==200 and r.json()['status']=='answered'
    assert client.post('/v2/sales/reviews/'+review['id']+'/answered',json={'version':r.json()['version'],'text':''}).status_code==409
    from apps.api.workspace_models import Review
    with Session(app.state.engine) as db:
        row=db.get(Review,review['id']);assert row.draft=='Спасибо! Пишите [EMAIL]'
    # A later load does not reopen a review answered in the cabinet.
    finish(capture(client,accounts['wb'],'reviews'),[feedback('f1',5,'Вкусно')])
    with Session(app.state.engine) as db:assert db.get(Review,review['id']).status=='answered'
    login(client,'viewer');assert client.put('/v2/sales/review-templates/positive',json={**body,'version':1}).status_code==403
    assert client.post('/v2/sales/reviews/'+review['id']+'/answered',json={'version':1}).status_code==403


def test_review_insights_themes_and_falling_rating(client,monkeypatch):
    from apps.api.services import review_insights_v2
    from apps.api.services.review_insights_v2 import themes
    from apps.api.services.review_replies_v2 import topic
    assert themes('Прислали не тот вкус, и срок годности истекает через месяц',2,False)==['wrong_item','expiry']
    assert themes('Этот камень я нашла на дне чашки',3,False)==['safety'] and themes('Не понравилось',1,False)==['taste']
    assert themes('Без текста',2,False)==['other'] and themes('Отличный срок годности',5,False)==[]
    # Praise inside a low review is not a complaint; a 4-star review counts only for assembly, expiry or packaging.
    assert themes('Достоинства: дорого, но вкусно Недостатки: слиплось',2,False)==['taste'] and themes('Суховат',4,False)==[]
    assert topic(2,'Вместо вишнёвого пришёл с маракуйей',False)=='wrong_item' and topic(2,'Просрочен',False)=='expiry' and topic(5,'Срок годности большой',False)=='positive'
    monkeypatch.setattr(review_insights_v2,'moscow_today',lambda:DAY+timedelta(days=1))
    accounts=setup(client,monkeypatch)
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo',SKU.status=='active').order_by(SKU.code))
        db.add(Offer(tenant_id='demo',account_id=accounts['wb']['id'],external_sku='123',article='ST-001',sku_id=sku.id));db.commit();sku_id=sku.id
    at=lambda f,days:{**f,'createdDate':str(DAY-timedelta(days=days))+'T09:00:00Z'}
    rows=[at(feedback(f'old{i}',5,'Отлично'),40+i) for i in range(6)]+[at(feedback(f'new{i}',5),i) for i in range(3)]
    rows+=[at(feedback('bad1',2,'Прислали не тот вкус'),1),at(feedback('bad2',1,'Слипшийся и приторный'),2),at(feedback('bad3',3,'Без текста'),3)]
    finish(capture(client,accounts['wb'],'reviews'),rows)
    data=client.get('/v2/sales/reviews/insights').json()
    assert data['summary']=={'reviews':12,'recent':6,'complaints':3,'falling':1}
    by={t['code']:t for t in data['themes']}
    assert by['wrong_item']['recent']==1 and by['wrong_item']['products'][0]['id']==sku_id and by['taste']['quotes'][0]['rating']==1
    assert by['other']['recent']==1 and 'safety' not in by
    product=data['products'][0]
    assert product['id']==sku_id and product['average']=='3.50' and product['before']=='5.00' and product['falling'] and product['negative']==3
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    from apps.api.services.workspace_signals import run
    with Session(app.state.engine) as db:
        rule=Rule(tenant_id='demo',code='S7',mode='active',config={'min_reviews':5});db.add(rule);db.flush()
        assert run(db,rule)['created']==1
        task=db.scalar(select(Task).where(Task.source=='v2.s7',Task.status!='done'))
        assert task.object_ref==sku_id and task.role=='product_manager' and '3,50 ★ за 30 дней, было 5,00' in task.title and 'пересорт и недовложение — 1' in task.title
        # Fewer reviews than the rule needs: no longer a signal, the task closes.
        rule.config={'min_reviews':7};db.flush();assert run(db,rule)['closed']==1
        db.rollback()
    brief=client.get('/v2/me/brief').json()
    assert any(a['key']=='rating' and a['href']=='/sales/reviews/insights' for a in brief['attention'])


def test_wb_questions_unanswered_first_then_answered_since_window():
    client=FakeClient({'data':{'questions':[{'id':'q1','text':'?','createdDate':'2026-10-01T10:00:00Z'}]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','questions',DAY,DAY,{},client=client))
    assert not done and cursor=={'answered':True,'skip':0} and client.calls[0][0]=='/api/v1/questions' and client.calls[0][1]['isAnswered']=='false'
    rows,cursor,done=asyncio.run(fetch_page('wb','questions',DAY,DAY,cursor,client=client))
    assert done and client.calls[1][1]['isAnswered']=='true' and 'dateFrom' in client.calls[1][1]


def test_questions_capture_drafts_answers_and_rule_s15(client,monkeypatch):
    from datetime import datetime, timezone
    from apps.api.services import content_v2
    monkeypatch.setattr(content_v2,'moscow_today',lambda:DAY)
    accounts=setup(client,monkeypatch)
    chars=[{'name':n,'value':v} for n,v in (('Состав',['эритрит','какао']),('Срок годности',['6 мес']),('Энергетическая ценность калории (на 100 гр.)',120))]
    finish(capture(client,accounts['wb'],'catalog'),[{'nmID':7,'vendorCode':'ST-7','title':'Зефир','subjectName':'Зефир','characteristics':chars,'sizes':[]}])
    old=(datetime.now(timezone.utc)-timedelta(hours=30)).isoformat().replace('+00:00','Z')
    fresh=(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat().replace('+00:00','Z')
    product={'nmId':7,'productName':'Зефир','supplierArticle':'ST-7'}
    rows=[{'id':'q1','text':'Какой состав и есть ли сахар?','createdDate':old,'answer':None,'productDetails':product,'userName':'Анна'},
          {'id':'q2','text':'Сколько грамм белка?','createdDate':fresh,'answer':None,'productDetails':product},
          {'id':'q3','text':'Когда будет в наличии?','createdDate':fresh,'answer':None,'productDetails':product},
          {'id':'q4','text':'Какой срок?','createdDate':old,'answer':{'text':'6 месяцев'},'productDetails':product}]
    finish(capture(client,accounts['wb'],'questions'),rows)
    data=client.get('/v2/sales/reviews/questions').json()
    by={q['id']:q for q in data['waiting']}
    assert data['summary']['waiting']==3 and data['summary']['over_day']==1 and data['answered'][0]['id']=='q4'
    assert by['q1']['suggestion']=='Здравствуйте! Состав: эритрит, какао. Если остались вопросы — пишите, будем рады помочь!'
    assert [t['code'] for t in by['q2']['topics']]==['nutrition'] and 'белки / жиры / углеводы' not in by['q2']['suggestion'] and '120 ккал' in by['q2']['suggestion']
    assert by['q2']['missing']==['Белки, жиры, углеводы'] and by['q3']['suggestion'] is None and by['q1']['sku_id']
    with Session(app.state.engine) as db:
        assert all('userName' not in f.raw for f in db.scalars(select(Fact).where(Fact.kind=='questions')))
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    from apps.api.services.workspace_signals import run
    with Session(app.state.engine) as db:
        rule=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S15'))
        if rule is None:rule=Rule(tenant_id='demo',code='S15',mode='active',config={'hours':24});db.add(rule)
        rule.mode='active';db.flush()
        assert run(db,rule)['created']==1
        task=db.scalar(select(Task).where(Task.source=='v2.s15',Task.status!='done'))
        assert task.object_ref=='q1' and task.role=='marketplace_manager' and 'Какой состав' in task.title
        db.commit()
    # Answered in the cabinet: the next load has no q1 among unanswered questions.
    finish(capture(client,accounts['wb'],'questions'),rows[1:])
    assert {q['id'] for q in client.get('/v2/sales/reviews/questions').json()['waiting']}=={'q2','q3'}
    with Session(app.state.engine) as db:
        rule=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S15'))
        assert run(db,rule)['closed']==1
        db.rollback()
    brief=client.get('/v2/me/brief').json()
    assert not any(a['key']=='questions' for a in brief['attention'])
    login(client,'logistician');assert client.get('/v2/sales/reviews/questions').status_code==403


def test_wb_ads_list_then_statistics_by_fifty():
    groups={'adverts':[{'type':9,'status':9,'count':1,'advert_list':[{'advertId':1,'changeTime':'2025-01-01T00:00:00+03:00'}]},
                       {'type':9,'status':7,'count':2,'advert_list':[{'advertId':2,'changeTime':str(DAY)+'T10:00:00+03:00'},{'advertId':3,'changeTime':'2025-01-01T00:00:00+03:00'}]},
                       {'type':8,'status':8,'count':1,'advert_list':[{'advertId':4,'changeTime':str(DAY)+'T10:00:00+03:00'}]}]}
    listing=FakeClient(groups)
    rows,cursor,done=asyncio.run(fetch_page('wb','ads',DAY,DAY,{},client=listing))
    # Active campaigns always; completed ones only if they ran in the window; declined never.
    assert rows==[] and not done and cursor=={'stage':'stats','ids':[1,2],'offset':0} and listing.calls[0][0]=='/adv/v1/promotion/count'
    stats=FakeClient([{'advertId':1,'days':[]}])
    rows,cursor,done=asyncio.run(fetch_page('wb','ads',DAY,DAY,cursor,client=stats))
    assert done and stats.calls[0]==('/adv/v3/fullstats',{'ids':'1,2','beginDate':str(DAY),'endDate':str(DAY)})
    assert asyncio.run(fetch_page('wb','ads',DAY,DAY,{'stage':'stats','ids':[1],'offset':0},client=FakeClient(None)))[0]==[]
    assert request_interval('wb','ads')>=3600


def test_ads_spend_drr_and_rule_s5(client,monkeypatch):
    from apps.api.services import ads_v2
    monkeypatch.setattr(ads_v2,'moscow_today',lambda:DAY+timedelta(days=1))
    accounts=setup(client,monkeypatch)
    finish(capture(client,accounts['wb'],'catalog'),[{'nmID':7,'vendorCode':'ST-7','title':'Зефир','sizes':[]},{'nmID':8,'vendorCode':'ST-8','title':'Пастила','sizes':[]}])
    sales=[{**wb('1000',f'S{i}'),'nmId':7,'supplierArticle':'ST-7'} for i in range(5)]
    finish(capture(client,accounts['wb'],'sales'),sales)
    def nm(n,spend,orders,price):return {'nmId':n,'name':'x','views':1000,'clicks':50,'atbs':5,'orders':orders,'shks':orders,'sum':spend,'sum_price':price}
    day={'date':str(DAY)+'T00:00:00+03:00','apps':[{'appType':1,'nms':[nm(7,600,2,2000),nm(8,1500,0,0)]},{'appType':32,'nms':[nm(7,400,1,1000)]}]}
    outside={'date':str(DAY-timedelta(days=40)),'apps':[{'appType':1,'nms':[nm(7,999,9,9)]}]}
    job=capture(client,accounts['wb'],'ads')
    finish(job,[{'advertId':11,'days':[day,outside]}])
    data=client.get('/v2/sales/ads').json()
    by={i['nm_ids'][0]:i for i in data['items']}
    # Placements are summed; days outside the window are dropped.
    assert by['7']['spend']=='1000.00' and by['7']['orders']==3 and by['7']['clicks']==100 and by['7']['revenue']=='5000.00' and by['7']['drr']=='20.0' and by['7']['cpo']=='333.33'
    assert by['8']['orders']==0 and by['8']['drr'] is None and data['summary']=={**data['summary'],'spend':'2500.00','orders':3,'campaigns':1}
    assert data['campaigns'][0]['id']=='11' and data['campaigns'][0]['products']==2 and data['days'][0]['spend']=='2500.00'
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    from apps.api.services.workspace_signals import run
    with Session(app.state.engine) as db:
        rule=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S5'))
        if rule is None:rule=Rule(tenant_id='demo',code='S5',mode='active',config={'drr':15,'min_spend':1000});db.add(rule)
        rule.mode='active';rule.config={'drr':15,'min_spend':1000};db.flush()
        assert run(db,rule)['created']==2
        titles=sorted(t.title for t in db.scalars(select(Task).where(Task.source=='v2.s5')))
        assert 'ДРР 20,0 %' in titles[0]+titles[1] and any('заказов с рекламы нет' in t for t in titles)
        rule.config={'drr':25,'min_spend':1000};db.flush()
        assert run(db,rule)['closed']==1
        db.rollback()
    brief=client.get('/v2/me/brief').json()
    assert any(a['key']=='ads' and a['count']==2 and a['href']=='/sales/ads' for a in brief['attention'])
    login(client,'logistician');assert client.get('/v2/sales/ads').status_code==403


def test_wb_funnel_week_against_week_and_drop_causes(client,monkeypatch):
    source=FakeClient({'data':{'products':[]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','funnel',DAY,DAY,{},client=source))
    body=source.calls[0][1]
    assert done and source.calls[0][0]=='/api/analytics/v3/sales-funnel/products'
    assert body['selectedPeriod']=={'start':str(DAY-timedelta(days=7)),'end':str(DAY-timedelta(days=1))} and body['pastPeriod']['end']==str(DAY-timedelta(days=8))
    accounts=setup(client,monkeypatch)
    finish(capture(client,accounts['wb'],'catalog'),[{'nmID':7,'vendorCode':'ST-7','title':'Зефир','sizes':[]}])
    def stat(opens,cart,orders):return {'openCount':opens,'cartCount':cart,'orderCount':orders,'orderSum':orders*500,'buyoutCount':orders,'wbClub':{'orderCount':1}}
    row={'product':{'nmId':7,'title':'Зефир','vendorCode':'ST-7','productRating':4.8},'statistic':{'selected':stat(500,40,20),'past':stat(1000,80,40)}}
    finish(capture(client,accounts['wb'],'funnel'),[row])
    from apps.api.services.funnel_v2 import by_product, causes
    with Session(app.state.engine) as db:
        sku=db.scalar(select(Offer.sku_id).where(Offer.external_sku=='7'))
        f=by_product(db,'demo')[sku]
        assert 'wbClub' not in db.scalar(select(Fact.raw).where(Fact.kind=='funnel'))['selected']
    assert f['now']['openCount']==500 and f['before']['openCount']==1000 and f['now']['to_cart']==8.0 and f['now']['to_order']==50.0 and f['rating']==4.8
    # Half the opens at the same conversion: the cause is visibility, not the card.
    found=causes(f)
    assert len(found)==1 and 'открывали на 50 % реже (1000 → 500)' in found[0]
    f['now']['to_cart']=4.0
    assert any('в корзину кладут реже — 8,0 % → 4,0 %' in c for c in causes(f))
    # A new load replaces the snapshot.
    finish(capture(client,accounts['wb'],'funnel'),[])
    with Session(app.state.engine) as db:assert by_product(db,'demo')=={}
    login(client);assert client.get('/v2/products/'+sku+'/sales').json()['funnel'] is None


def test_status_hides_streams_that_can_never_load(client,monkeypatch):
    from apps.api.connectors.marketplace_work import CONTRACTS
    setup(client,monkeypatch)
    r=client.get('/v2/integrations/status');assert r.status_code==200,r.text
    shown={(i['provider'],i['kind']) for i in r.json()['items']}
    # Supported but unverified optional sources are visible as switched off.
    assert ('wb','questions') in shown and ('wb','funnel') in shown and not shown-set(CONTRACTS)
    assert ('ozon','reviews') in shown and ('ozon','ads') not in shown and ('ozon','funnel') in shown
    # A stream paused with an old error is shown as off, not as a failed load.
    with Session(app.state.engine) as db:
        stream=db.scalar(select(Stream).join(Account,Account.id==Stream.account_id).where(Account.provider=='wb',Stream.kind=='finance'))
        stream.enabled,stream.error=False,'Ключ отклонён или не имеет права на чтение отчёта.';db.commit()
    items={(i['provider'],i['kind']):i for i in client.get('/v2/integrations/status').json()['items']}
    assert items['wb','finance']['status']=='off' and items['wb','finance']['has_error']


def test_saved_page_resets_attempts_so_backoff_counts_failures_only(client,monkeypatch):
    from apps.api.connectors.http import TransientError
    account=setup(client,monkeypatch)['ozon']
    job_id=capture(client,account,'sales',DAY,DAY+timedelta(days=2))
    with Session(app.state.engine) as db:db.get(Job,job_id).attempts=40;db.commit()
    due();lease=service.claim_job(app.state.engine)
    async def page(*args,**kwargs):return [], {'day':str(DAY+timedelta(days=1)),'last_id':''}, False
    with patch.object(service,'fetch_page',page):assert asyncio.run(service.process_one(app.state.engine,lease))
    with Session(app.state.engine) as db:assert db.get(Job,job_id).attempts==0
    due();lease=service.claim_job(app.state.engine)
    async def down(*args,**kwargs):raise TransientError('network_unavailable')
    with patch.object(service,'fetch_page',down):assert not asyncio.run(service.process_one(app.state.engine,lease))
    with Session(app.state.engine) as db:
        job=db.get(Job,job_id)
        # One failure after progress waits about a minute, not an hour.
        assert job.status=='retry' and job.attempts==1 and (service.instant(job.next_attempt_at)-now()).total_seconds()<120
        # A single network error is not yet a task for the administrator.
        assert not db.scalar(select(Task).where(Task.source=='marketplace_sync',Task.status!='done'))


def test_source_outage_retried_by_the_job_is_not_a_worker_failure(client,monkeypatch):
    from apps.api.connectors.http import TransientError
    account=setup(client,monkeypatch)['ozon'];job_id=capture(client,account,'sales',DAY,DAY+timedelta(days=2))
    async def down(*args,**kwargs):raise TransientError('source_unavailable',500)
    with patch.object(service,'fetch_page',down):
        due();assert service.tick(app.state.engine)=={'processed':1,'failed':0,'deferred':0,'retried':1}
        # The third failure in a row needs a person: the worker reports it.
        with Session(app.state.engine) as db:db.get(Job,job_id).attempts=2;db.commit()
        due();assert service.tick(app.state.engine)['failed']==1


def test_s13_flags_streams_with_errors_and_streams_gone_quiet(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    from apps.api.services.workspace_signals import run
    with Session(app.state.engine) as db:
        streams={(a.provider,s.kind):s for s,a in db.execute(select(Stream,Account).join(Account,Account.id==Stream.account_id))}
        for s in streams.values():s.enabled=True;s.error=None;s.last_success_at=now()
        # Never loaded, with an error; and a one-off error after a fresh success.
        streams['wb','sales'].error='Ключ отклонён';streams['wb','sales'].last_success_at=None
        streams['ozon','prices'].error='Нет связи с API площадки.'
        # Loaded yesterday, hourly: the loader stopped without recording an error.
        streams['ozon','stocks'].last_success_at=now()-timedelta(days=1)
        rule=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S13'))
        if rule is None:rule=Rule(tenant_id='demo',code='S13',mode='active',config={});db.add(rule)
        rule.mode='active';db.flush()
        assert run(db,rule)['created']==2
        titles=sorted(t.title for t in db.scalars(select(Task).where(Task.source=='marketplace_sync',Task.status!='done')))
        assert titles[0].startswith('Загрузка OZON · остатки не обновлялась с') and titles[1]=='Исправить загрузку WB · продажи: Ключ отклонён'
        streams['ozon','stocks'].last_success_at=now();db.flush()
        assert run(db,rule)['closed']==1
        db.rollback()


def test_archived_ozon_card_links_its_sales_to_an_archived_product(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    live={'id':1,'sku':101,'offer_id':'1209000001','name':'Живой набор','is_archived':False,'sources':[{'sku':101}]}
    old={'id':2,'sku':202,'offer_id':'1209000002','name':'Старый набор','is_archived':True,'sources':[{'sku':202}]}
    finish(capture(client,accounts['ozon'],'catalog'),[live,old])
    with Session(app.state.engine) as db:
        status={code:status for code,status in db.execute(select(SKU.code,SKU.status).where(SKU.code.in_(['1209000001','1209000002'])))}
        assert status=={'1209000001':'active','1209000002':'archived'}
        assert db.scalar(select(Offer.sku_id).where(Offer.external_sku=='202')) is not None


def test_wb_promo_calendar_list_then_details_and_overview(client,monkeypatch):
    listing=FakeClient({'data':{'promotions':[{'id':5,'name':'Осень'},{'id':3,'name':'Скоро'}]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','promos',DAY,DAY,{},client=listing))
    assert rows==[] and not done and cursor=={'stage':'details','ids':[3,5],'offset':0} and listing.calls[0][1]['allPromo']=='true'
    assert listing.calls[0][1]['startDateTime']==str(DAY)+'T00:00:00Z' and request_interval('wb','promos')>=3600
    details=FakeClient({'data':{'promotions':[]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','promos',DAY,DAY,cursor,client=details))
    assert done and details.calls[0]==('/api/v1/calendar/promotions/details',{'promotionIDs':[3,5]})
    accounts=setup(client,monkeypatch)
    from datetime import datetime, timezone
    iso=lambda d:d.strftime('%Y-%m-%dT%H:%M:%SZ')
    current=datetime.now(timezone.utc)
    running={'id':5,'name':'Осень','type':'regular','startDateTime':iso(current-timedelta(days=1)),'endDateTime':iso(current+timedelta(days=5)),
             'inPromoActionTotal':4,'inPromoActionLeftovers':3,'notInPromoActionTotal':9,'notInPromoActionLeftovers':6,'participationPercentage':30,
             'ranging':[{'participationRate':50,'boost':3}]}
    soon={'id':3,'name':'Скоро','type':'auto','startDateTime':iso(current+timedelta(days=10)),'endDateTime':iso(current+timedelta(days=12))}
    ended={'id':1,'name':'Прошла','type':'regular','startDateTime':iso(current-timedelta(days=9)),'endDateTime':iso(current-timedelta(days=2))}
    finish(capture(client,accounts['wb'],'promos'),[running,soon,ended])
    data=client.get('/v2/sales/promos').json()
    assert [p['id'] for p in data['items']]==['5','3'] and data['items'][0]['status']=='now' and data['items'][1]['auto']
    assert data['summary']=={'now':1,'soon':1,'in_now':4,'thin':0} and data['items'][0]['ranging']==[{'condition':None,'rate':50,'boost':3}]
    # The next load replaces the calendar.
    finish(capture(client,accounts['wb'],'promos'),[soon])
    assert [p['id'] for p in client.get('/v2/sales/promos').json()['items']]==['3']
    login(client,'logistician');assert client.get('/v2/sales/promos').status_code==403


def test_job_queued_behind_a_rate_limited_one_shows_when_that_one_retries(client,monkeypatch):
    from uuid import uuid4
    from sqlalchemy.orm import make_transient
    accounts=setup(client,monkeypatch)
    blocking=capture(client,accounts['wb'],'finance',DAY,DAY+timedelta(days=6))
    retry_at=now()+timedelta(hours=3)
    with Session(app.state.engine) as db:
        first=db.get(Job,blocking);first.status,first.next_attempt_at,first.error='retry',retry_at,'Площадка ограничила запросы. Повторите через 719 мин.'
        db.get(Stream,first.stream_id).enabled=True;db.commit()
        # A later history chunk of the same stream, due two hours ago but waiting its turn.
        second=db.get(Job,blocking);db.expunge(second);make_transient(second)
        second.id,second.status,second.error=str(uuid4()),'scheduled',None
        second.next_attempt_at,second.created_at=now()-timedelta(hours=2),now()+timedelta(seconds=1)
        db.add(second);db.commit()
    login(client)
    item=next(i for i in client.get('/v2/integrations/status').json()['items'] if (i['provider'],i['kind'])==('wb','finance'))
    assert item['status']=='waiting' and item['next_step'].startswith('В очереди за предыдущей загрузкой')
    assert item['next_attempt_at'][:16]==retry_at.isoformat()[:16]


def test_ym_scheduler_reloads_partial_and_missing_history_before_the_rolling_window(client,monkeypatch):
    setup(client,monkeypatch)
    monkeypatch.setenv('YANDEX_API_TOKEN','synthetic-yandex-secret');monkeypatch.setenv('YANDEX_BUSINESS_ID','9')
    monkeypatch.setattr(service.legacy,'today',lambda:DAY)
    with Session(app.state.engine) as db:
        account=next(a for a in service.ensure_accounts(db,'demo') if a.provider=='ym')
        stream=db.scalar(select(Stream).where(Stream.account_id==account.id,Stream.kind=='sales'))
        def run():
            stream.enabled=True;stream.next_run_at=now()-timedelta(seconds=1);db.commit()
            service.schedule(db);db.commit()
            return db.scalars(select(Job).where(Job.stream_id==stream.id).order_by(Job.created_at.desc())).first()
        first=run()
        recent=DAY-timedelta(days=29)
        assert (first.since,first.until)==(recent,DAY)  # first load: the rolling window
        first.status='done';first.result={'coverage_scope':'partial'};db.commit()
        # Without any account activity there is no history to repair.
        assert (run().since,run().until)==(recent,DAY)
        # The account started 70 days before the rolling window: history begins there, not 120 days back.
        started=recent-timedelta(days=70)
        db.add(Fact(tenant_id='demo',account_id=account.id,kind='orders',day=started,external_sku='x',category='order',source_id='synthetic-order',job_id=first.id,
                    amount=Decimal('1'),quantity=1,payload_hash='h',revision=1,raw={}));db.commit()
        for job in db.scalars(select(Job).where(Job.stream_id==stream.id)):job.status='done';job.result={'coverage_scope':'partial'}
        db.commit()
        gap=run()
        assert (gap.since,gap.until)==(started,started+timedelta(days=29))
        gap.status='done';gap.result={'coverage_scope':'partial'};db.commit()
        # A window retried within a day and still partial does not block the next gap.
        later=run()
        assert (later.since,later.until)==(started+timedelta(days=30),started+timedelta(days=59))


def test_wb_reviews_answered_pages_skipped_while_fresh():
    """Basic token: 5 feedback requests an hour for reviews and questions together (prod 26.11)."""
    source=FakeClient({'data':{'feedbacks':[feedback('f1',5)]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','reviews',DAY,DAY,{'unanswered_only':True},client=source))
    assert done and len(source.calls)==1 and source.calls[0][1]['isAnswered']=='false'
    assert cursor=={'answered':False,'skip':1,'unanswered_only':True}


def test_wb_answered_reviews_reread_every_six_hours(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    with Session(app.state.engine) as db:
        stream=db.scalar(select(Stream).where(Stream.account_id==accounts['wb']['id'],Stream.kind=='reviews'))
        assert not service.answered_recently(db,stream,now())
        common=dict(tenant_id=stream.tenant_id,account_id=stream.account_id,stream_id=stream.id,kind='reviews',status='done',since=DAY,until=DAY,next_attempt_at=now())
        db.add(Job(**common,checkpoint={'answered':True,'skip':3},updated_at=now()-timedelta(hours=2)))
        db.add(Job(**common,checkpoint={'answered':False,'skip':1,'unanswered_only':True},updated_at=now()-timedelta(minutes=30)))
        db.commit()
        assert service.answered_recently(db,stream,now())
        assert not service.answered_recently(db,stream,now()+timedelta(hours=5))


def test_wb_finance_reads_a_short_page_as_the_last_one():
    from apps.api.connectors import marketplace_work as connector
    class Finance:
        def __init__(self,rows):self.rows,self.calls=rows,[]
        async def request(self,method,body,params=None):
            self.calls.append(body);return self.rows
    rows=[{'rrdId':i} for i in range(1,4)]
    source=Finance(rows)
    got,cursor,done=asyncio.run(fetch_page('wb','finance',DAY,DAY,{},client=source))
    assert got==rows and done and source.calls[0]['limit']==connector.WB_FINANCE_PAGE==100000 and source.calls[0]['rrdId']==0
    full=Finance([{'rrdId':i} for i in range(1,connector.WB_FINANCE_PAGE+1)])
    got,cursor,done=asyncio.run(fetch_page('wb','finance',DAY,DAY,{},client=full))
    assert not done and cursor=={'rrdId':connector.WB_FINANCE_PAGE}
    got,cursor,done=asyncio.run(fetch_page('wb','finance',DAY,DAY,{'rrdId':5},client=Finance([])))
    assert got==[] and done


def test_wb_statistics_orders_and_sales_do_not_share_a_cooldown():
    from apps.api.connectors.marketplace_work import wb_peers
    assert wb_peers('orders')==() and wb_peers('sales')==()
    assert wb_peers('reviews')==('questions',) and wb_peers('questions')==('reviews',)
