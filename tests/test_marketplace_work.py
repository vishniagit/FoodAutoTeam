"""Operating launch boundaries, using synthetic source responses only."""
import asyncio
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
import pytest
from sqlalchemy import select, update, func, text
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Task, now
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplacePage as Page, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceExpenseImport as ExpenseImport
from apps.api.services import marketplace_work as service
from apps.api.connectors.marketplace_work import fetch_page, request_interval
from apps.api.connectors.http import RateLimitError, ResponseError, AuthError
from test_api import client, login

DAY = date(2026,10,10)


def due():
    with Session(app.state.engine) as db:
        db.execute(update(Account).values(next_request_at=now()-timedelta(seconds=1)))
        db.execute(update(Stream).values(next_request_at=now()-timedelta(seconds=1)))
        db.execute(update(Job).where(Job.status.in_(service.ACTIVE)).values(next_attempt_at=now()-timedelta(seconds=1)))
        db.commit()


def wb(amount='100.25', identity='S1'):
    return {'saleID':identity,'nmId':123,'barcode':'0001','date':str(DAY)+'T10:00:00','lastChangeDate':str(DAY)+'T11:00:00','priceWithDisc':amount,'supplierArticle':'ST-001','subject':'Synthetic product'}


def finish(job_id, rows):
    due(); lease=service.claim_job(app.state.engine)
    assert lease and lease['id']==job_id
    async def response(*args,**kwargs): return rows, {'done':True}, True
    with patch.object(service,'fetch_page',response): assert asyncio.run(service.process_one(app.state.engine,lease))


def expense(account_id=None, amount='10.25', source='cost-a', complete=None, sku_id=None, sales_total=None):
    return {'source_key':source,'source_note':'Synthetic confirmed period documents','since':str(DAY),'until':str(DAY),'account_id':account_id,'control_total':amount,
        'complete_components':complete or [],'sales_control_total':sales_total,
        'rows':[{'source_id':source,'day':str(DAY),'category':'cost' if account_id else 'overhead','amount':amount,'sku_id':sku_id}]}


class FakeClient:
    def __init__(self,data):self.data=data;self.calls=[]
    async def request(self,method,payload):self.calls.append((method.path,payload));return self.data


def test_wb_sales_window_is_one_request_since_start():
    source=FakeClient([wb()])
    rows,cursor,done=asyncio.run(fetch_page('wb','sales',DAY,DAY+timedelta(days=30),{},client=source))
    assert rows==[wb()] and done and cursor=={'cursor':str(DAY)+'T00:00:00'}
    assert source.calls==[('/api/v1/supplier/sales',{'dateFrom':str(DAY)+'T00:00:00','flag':0})]
    empty=FakeClient([])
    assert asyncio.run(fetch_page('wb','sales',DAY,DAY,{},client=empty))[2]


def test_wb_sales_full_response_continues_from_last_change(monkeypatch):
    import apps.api.connectors.marketplace_work as connector
    monkeypatch.setattr(connector,'WB_STATISTICS_PAGE',2)
    source=FakeClient([wb(identity='S1'),{**wb(identity='S2'),'lastChangeDate':str(DAY)+'T12:00:00'}])
    rows,cursor,done=asyncio.run(fetch_page('wb','sales',DAY,DAY,{},client=source))
    assert len(rows)==2 and not done and cursor=={'cursor':str(DAY)+'T12:00:00'}
    stuck=FakeClient([wb(),wb()])
    with pytest.raises(ResponseError):asyncio.run(fetch_page('wb','sales',DAY,DAY,{'cursor':str(DAY)+'T11:00:00'},client=stuck))


def test_basic_wb_token_uses_conservative_two_hour_pacing(monkeypatch):
    import base64,json
    payload=base64.urlsafe_b64encode(json.dumps({'acc':1,'t':False}).encode()).decode().rstrip('=')
    monkeypatch.setenv('WB_API_TOKEN','header.'+payload+'.signature')
    assert request_interval('wb','sales')==7201
    assert request_interval('wb','orders')==10801
    assert request_interval('wb','finance')==43201
    # Feedbacks and Questions: one request per 12 minutes for the category.
    assert request_interval('wb','reviews')==request_interval('wb','questions')==721
    monkeypatch.setenv('WB_API_TOKEN','invalid')
    assert request_interval('wb','sales')==61
    assert request_interval('wb','reviews')==30
    assert request_interval('wb','finance')==61


def test_verified_wb_stock_and_ozon_stock_page_contracts():
    item={'nmID':1,'vendorCode':'A','name':'x','metrics':{'stockCount':4,'toClientCount':1,'fromClientCount':0,'lostOrdersCount':2.5,'availability':'deficient'}}
    wb_client=FakeClient({'data':{'items':[item]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','stocks',DAY,DAY,{},client=wb_client))
    assert done and cursor=={'offset':1}
    # One row for all WB warehouses, in the shape of a warehouse row.
    assert rows[0]|{'report':None}=={'nmId':1,'chrtId':'all','warehouseId':'wb','warehouseName':'Склады WB','quantity':4,'inWayToClient':1,'inWayFromClient':0,'vendorCode':'A','name':'x','report':None}
    assert rows[0]['report']['lostOrdersCount']==2.5 and wb_client.calls[0][0]=='/api/v2/stocks-report/products/products'
    body=wb_client.calls[0][1]
    assert body['stockType']=='wb' and body['currentPeriod']=={'start':str(DAY-timedelta(days=27)),'end':str(DAY)} and body['limit']==1000 and request_interval('wb','stocks')>=1800
    ozon_client=FakeClient({'items':[{'sku':1,'warehouse_id':2,'available_stock_count':3}]})
    rows,cursor,done=asyncio.run(fetch_page('ozon','stocks',DAY,DAY,{'skus':['1'],'offset':0},client=ozon_client))
    assert done and ozon_client.calls[0][1]=={'skus':[1]}
    with pytest.raises(ResponseError):asyncio.run(fetch_page('ozon','stocks',DAY,DAY,{},client=ozon_client))


def test_full_catalog_uses_all_visibility_and_persistent_info_step():
    listing=FakeClient({'result':{'items':[{'product_id':123,'offer_id':'fixture','sku':42}],'last_id':'cursor'}})
    rows,cursor,done=asyncio.run(fetch_page('ozon','catalog',DAY,DAY,{},client=listing))
    assert rows==[] and cursor['stage']=='info' and not done
    assert listing.calls[0][1]['filter']=={'visibility':'ALL'}
    info=FakeClient({'items':[{'sku':42,'offer_id':'fixture','name':'Synthetic item'}]})
    rows,next_cursor,done=asyncio.run(fetch_page('ozon','catalog',DAY,DAY,cursor,client=info))
    assert rows[0]['sku']==42 and next_cursor=={'last_id':'cursor','visibility':'ALL'} and not done
    # After the last listing page come archived cards (ALL leaves them out),
    # then the card content, then the load ends.
    rows,next_cursor,done=asyncio.run(fetch_page('ozon','catalog',DAY,DAY,{**cursor,'done':True},client=info))
    assert next_cursor=={'visibility':'ARCHIVED','last_id':''} and not done
    archived=FakeClient({'result':{'items':[{'product_id':7,'offer_id':'old'}],'last_id':''}})
    rows,next_cursor,done=asyncio.run(fetch_page('ozon','catalog',DAY,DAY,{'visibility':'ARCHIVED','last_id':''},client=archived))
    assert archived.calls[0][1]['filter']=={'visibility':'ARCHIVED'} and next_cursor['visibility']=='ARCHIVED' and next_cursor['done']
    rows,next_cursor,done=asyncio.run(fetch_page('ozon','catalog',DAY,DAY,next_cursor,client=info))
    assert next_cursor=={'stage':'attributes','last_id':''} and not done
    empty=FakeClient({'result':{'items':[],'last_id':'cursor'}})
    assert asyncio.run(fetch_page('ozon','catalog',DAY,DAY,{'last_id':'cursor'},client=empty))==([],{'visibility':'ARCHIVED','last_id':''},False)
    assert asyncio.run(fetch_page('ozon','catalog',DAY,DAY,{'visibility':'ARCHIVED','last_id':'c'},client=empty))==([],{'stage':'attributes','last_id':''},False)
    content=FakeClient({'result':[{'id':123,'sku':42,'attributes':[]}],'total':1,'last_id':'next'})
    rows,next_cursor,done=asyncio.run(fetch_page('ozon','catalog',DAY,DAY,next_cursor,client=content))
    assert not done and rows[0]['attributes']==[] and content.calls[0][0]=='/v4/product/info/attributes'
    assert content.calls[0][1]=={'filter':{'visibility':'ALL'},'limit':1000,'last_id':''}
    # Then Ozon's content score for the SKUs seen, 100 per request.
    assert next_cursor=={'stage':'rating','skus':[42],'offset':0}
    rating=FakeClient({'products':[{'sku':42,'rating':55,'groups':[]}]})
    rows,next_cursor,done=asyncio.run(fetch_page('ozon','catalog',DAY,DAY,next_cursor,client=rating))
    assert done and rows[0]['rating']==55 and rating.calls[0]==('/v1/product/rating-by-sku',{'skus':[42]})


def test_source_coverage_checks_all_calendar_days():
    class Window:
        status='done'
        def __init__(self,since,until):self.since=since;self.until=until
    assert not service.coverage([Window(DAY,DAY)],DAY-timedelta(days=1),DAY)
    assert service.coverage([Window(DAY-timedelta(days=1),DAY)],DAY-timedelta(days=1),DAY)


def test_wb_reversals_and_surcharges_are_classified():
    rows=[wb(identity='S1'),wb(identity='R1'),wb(identity='A1',amount='-5'),wb(identity='B1'),wb(identity='D1')]
    records=service.legacy.wb_rows(rows,DAY,DAY)
    assert sorted(r['kind'] for r in records)==['return','return','sale','sale']
    assert all(r['amount']>=0 for r in records)
    with pytest.raises(ResponseError):service.legacy.wb_rows([wb(identity='Q1')],DAY,DAY)

def setup(client, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_TENANT_ID','demo')
    monkeypatch.setenv('WB_ACCOUNT_ID','fixture-wb')
    monkeypatch.setenv('WB_API_TOKEN','synthetic-secret')
    monkeypatch.setenv('OZON_CLIENT_ID','fixture-ozon')
    monkeypatch.setenv('OZON_API_KEY','synthetic-secret')
    monkeypatch.setenv('MARKETPLACE_REPORTS_DB',str(app.state.engine.url.database)+'.reports')
    login(client)
    from apps.api.domains.marketplace_work import source_details
    with Session(app.state.engine) as db:
        service.ensure_accounts(db, 'demo')
        db.commit()
        result = source_details({'tenant_id': 'demo'}, db)
    return {row['provider']: row for row in result['accounts']}


def capture(client, account, kind='sales', since=DAY, until=DAY):
    with Session(client.app.state.engine) as db:
        stream = db.scalar(select(Stream).where(Stream.account_id == account['id'], Stream.kind == kind))
        job, _ = service.enqueue(db, stream, since, until)
        db.flush()
        identity = job.id
        db.commit()
        return identity
