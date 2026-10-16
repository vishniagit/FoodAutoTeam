"""New products at the start of sales, and stages that stall."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_api import client,login
from test_stock_signals_v2 import seed
from apps.api.main import app
from apps.api.models import now
from apps.api.workspace_models import Idea
from apps.api.marketplace_work_models import MarketplaceFact as Fact, MarketplaceAccount as Account
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.services.pipeline_v2 import launches


def history():
    """A sale of another product 60 days ago: sales are loaded long enough to call a first sale new."""
    with Session(app.state.engine) as db:
        a=db.scalar(select(Account.id).where(Account.provider=='wb'))
        db.add(Fact(tenant_id='demo',account_id=a,kind='sales',source_id='old',external_sku='zzz',day=moscow_today()-timedelta(days=60),category='sale',amount=Decimal(1),quantity=1,raw={},payload_hash='0'*64,job_id='x'));db.commit()


def launch(client,sku):
    login(client);r=client.get('/v2/products/pipeline');assert r.status_code==200,r.text
    d=r.json();return d,next(i for i in d['items'] if i['id']==sku and i['stage']=='selling')


def test_first_weeks_of_a_new_product(client):
    sku=seed([('W1','Москва','POPULAR',10)],[(p,d,1,{}) for d in range(2,10) for p in ('wb','ozon')]);history()
    d,i=launch(client,sku)
    facts={f['label']:f['value'] for f in i['facts']}
    assert i['status']=='going' and i['tone']=='success' and i['days']==9 and facts['Продано']=='16 шт. (WB 8 · Ozon 8)' and facts['Доступно к продаже']=='Ozon 10 шт.'
    assert d['selling']['going']==1 and {s['key']:s['count'] for s in d['stages']}['selling']>=1


def test_launch_that_stopped_selling_and_ran_out(client):
    sku=seed([('W1','Москва','POPULAR',0)],[(p,d,1,{}) for d in range(20,30) for p in ('wb','ozon')]);history()
    _,i=launch(client,sku)
    assert i['status']=='stalled' and i['tone']=='error' and i['next'].startswith('Продажи остановились 20 дней назад — товар закончился на складах площадок')


def test_new_product_selling_on_one_marketplace_only(client):
    sku=seed([('W1','Москва','POPULAR',10)],[('wb',d,1,{}) for d in range(2,10)]);history()
    _,i=launch(client,sku)
    assert i['status']=='one_channel' and i['next']=='Продаётся только на WB — на Ozon продаж нет: проверьте запас и карточку там'


def test_product_from_a_launch_request_waits_for_its_first_sale(client):
    sku=seed([('W1','Москва','POPULAR',0)],[])
    with Session(app.state.engine) as db:
        [i]=launches(db,'demo',{sku:object()})
    assert i['status']=='waiting' and i['from_request'] and i['next'].startswith('Отгрузите товар на склады площадок')


def test_idea_stuck_at_its_stage(client):
    login(client)
    assert client.post('/ideas',json={'title':'Пастила яблочная','concept':'Без сахара, 200 г','price':'500','cost':'150'}).status_code in (200,201)
    with Session(app.state.engine) as db:
        db.execute(update(Idea).where(Idea.title=='Пастила яблочная').values(updated_at=now()-timedelta(days=20)));db.commit()
    d=client.get('/v2/products/pipeline').json();i=next(x for x in d['items'] if x['title']=='Пастила яблочная')
    assert i['stage']=='idea' and i['days']==20 and i['stale'] and d['stuck']>=1


def test_stopped_launch_names_stock_ozon_does_not_sell(client):
    sku=seed([('W1','Москва','POPULAR',0)],[('ozon',d,1,{}) for d in range(20,30)]);history()
    with Session(app.state.engine) as db:
        a=db.scalar(select(Account.id).where(Account.provider=='ozon'))
        db.add(Fact(tenant_id='demo',account_id=a,kind='stocks',source_id='blocked',external_sku='456',day=moscow_today(),category='stock_not_being_sold',amount=None,quantity=40,warehouse='W1',raw={},payload_hash='0'*64,job_id='x'));db.commit()
    _,i=launch(client,sku)
    facts={f['label']:f['value'] for f in i['facts']}
    assert i['status']=='stalled' and 'Ozon его не продаёт (недоступно к продаже — 40 шт.)' in i['next'] and facts['Ozon не продаёт']=='недоступно к продаже — 40 шт.'
