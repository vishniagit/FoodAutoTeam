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


def setup(client, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_TENANT_ID','demo')
    monkeypatch.setenv('WB_ACCOUNT_ID','fixture-wb')
    monkeypatch.setenv('WB_API_TOKEN','synthetic-secret')
    monkeypatch.setenv('OZON_CLIENT_ID','fixture-ozon')
    monkeypatch.setenv('OZON_API_KEY','synthetic-secret')
    monkeypatch.setenv('MARKETPLACE_REPORTS_DB',str(app.state.engine.url.database)+'.reports')
    login(client)
    result=client.post('/marketplace-work/setup')
    assert result.status_code==200,result.text
    return {row['provider']:row for row in result.json()['accounts']}


def capture(client, account, kind='sales', since=DAY, until=DAY):
    response=client.post('/marketplace-work/accounts/'+account['id']+'/capture',json={'kind':kind,'since':str(since),'until':str(until)})
    assert response.status_code==202,response.text
    return response.json()['id']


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


def test_jobs_survive_sessions_and_key_rotation(client,monkeypatch):
    accounts=setup(client,monkeypatch); first=capture(client,accounts['wb'])
    assert capture(client,accounts['wb'])==first
    monkeypatch.setenv('WB_API_TOKEN','rotated-secret')
    refreshed=client.post('/marketplace-work/setup').json()
    assert next(row['id'] for row in refreshed['accounts'] if row['provider']=='wb')==accounts['wb']['id']
    finish(first,[wb()])
    cached=client.get('/marketplace-reports',params={'since':str(DAY),'until':str(DAY)}).json()
    assert cached['sources'][0]['report']['totals']['net_amount']=='100.25'
    assert client.get('/marketplace-reports/jobs/'+first).json()['status']=='done'
    login(client,'viewer');assert client.get('/marketplace-work/profit',params={'since':str(DAY),'until':str(DAY)}).status_code==403


def test_another_seller_identity_cannot_use_current_server_key(client,monkeypatch):
    account=setup(client,monkeypatch)['wb'];monkeypatch.setenv('WB_ACCOUNT_ID','another-seller')
    source=next(row for row in client.get('/marketplace-work/sources').json()['accounts'] if row['id']==account['id'])
    assert source['configured'] is False
    assert client.post('/marketplace-work/accounts/'+account['id']+'/capture',json={'kind':'sales','since':str(DAY),'until':str(DAY)}).status_code==422
    stream=account['streams'][0]
    assert client.put('/marketplace-work/streams/'+stream['id'],json={'version':stream['version'],'enabled':True,'interval_minutes':60}).status_code==422


def test_zero_expense_files_have_period_specific_identity(client,monkeypatch):
    account=setup(client,monkeypatch)['wb']
    body={'csv_text':'source_id;day;category;amount\n','source_note':'Synthetic zero expense evidence','account_id':account['id'],'control_total':'0.00','complete_components':['cost']}
    first=client.post('/marketplace-work/expense-imports/csv-preview',json={**body,'since':str(DAY),'until':str(DAY)}).json()
    previous=DAY-timedelta(days=31)
    second=client.post('/marketplace-work/expense-imports/csv-preview',json={**body,'since':str(previous),'until':str(previous)}).json()
    assert first['id']!=second['id']


def test_page_checkpoint_restart_and_late_worker_fenced(client,monkeypatch):
    account=setup(client,monkeypatch)['wb']; job_id=capture(client,account)
    due();lease=service.claim_job(app.state.engine)
    assert service.claim_job(app.state.engine) is None
    with Session(app.state.engine) as db:
        job=db.get(Job,job_id);job.error='Previous source cooldown';db.get(Stream,job.stream_id).error=job.error;db.commit()
    async def first(*args,**kwargs):return [wb()],{'cursor':'next'},False
    with patch.object(service,'fetch_page',first):assert asyncio.run(service.process_one(app.state.engine,lease))
    with Session(app.state.engine) as db:
        job=db.get(Job,job_id);assert job.pages==1 and job.checkpoint=={'cursor':'next'}
        assert job.error is None and db.get(Stream,job.stream_id).error is None
        assert db.scalar(select(func.count()).select_from(Fact))==0
    due();next_lease=service.claim_job(app.state.engine);assert next_lease['checkpoint']=={'cursor':'next'}
    async def last(*args,**kwargs):return [],{'cursor':'next'},True
    with patch.object(service,'fetch_page',last):
        assert asyncio.run(service.process_one(app.state.engine,lease)) is False
        assert asyncio.run(service.process_one(app.state.engine,next_lease))
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Page))==2
        assert db.scalar(select(func.count()).select_from(Fact).where(Fact.kind=='sales'))==1
        with pytest.raises(Exception):db.execute(text('DELETE FROM marketplace_sync_pages'));db.commit()
        db.rollback()


def test_overlap_is_idempotent_and_correction_keeps_original_pages(client,monkeypatch):
    account=setup(client,monkeypatch)['wb']
    finish(capture(client,account),[wb(),wb()])
    finish(capture(client,account,since=DAY-timedelta(days=1)),[wb('200.25')])
    with Session(app.state.engine) as db:
        facts=db.scalars(select(Fact).where(Fact.kind=='sales')).all()
        assert len(facts)==1 and facts[0].amount==Decimal('200.25') and facts[0].revision==2
        assert db.scalar(select(func.count()).select_from(Page))==2
        assert db.scalar(select(func.count()).select_from(Task).where(Task.source=='marketplace_mapping'))==1


def test_persistent_429_preserves_old_data_and_source_interval(client,monkeypatch):
    account=setup(client,monkeypatch)['wb'];finish(capture(client,account),[wb()])
    job_id=capture(client,account);due();lease=service.claim_job(app.state.engine)
    async def limited(*args,**kwargs):
        error=RateLimitError('blocked',429);error.retry_after=6661;raise error
    # A limit defers the job: not a failure, and a stream with data is not reported broken.
    with patch.object(service,'fetch_page',limited):assert asyncio.run(service.process_one(app.state.engine,lease)) is None
    with Session(app.state.engine) as db:
        job=db.get(Job,job_id);assert job.status=='retry' and job.error and db.get(Stream,job.stream_id).error is None
        # WB limits are per API category: the stream waits, the account does not.
        assert (service.instant(db.get(Stream,job.stream_id).next_request_at)-now()).total_seconds()>6600
        assert (service.instant(db.get(Account,account['id']).next_request_at)-now()).total_seconds()<120
        assert db.scalar(select(Fact.amount).where(Fact.kind=='sales'))==Decimal('100.25')
    assert service.claim_job(app.state.engine) is None


def test_wb_reviews_and_questions_share_the_feedbacks_limit(client,monkeypatch):
    account=setup(client,monkeypatch)['wb'];reviews=capture(client,account,'reviews');questions=capture(client,account,'questions');due()
    def stream(db,kind):return db.scalar(select(Stream).where(Stream.account_id==account['id'],Stream.kind==kind))
    with Session(app.state.engine) as db:
        stream(db,'reviews').next_request_at=now()+timedelta(minutes=10);db.commit()
    # A recent reviews request holds the questions stream as well.
    assert service.claim_job(app.state.engine) is None
    due();lease=service.claim_job(app.state.engine);assert lease and lease['id'] in (reviews,questions)
    async def limited(*args,**kwargs):
        error=RateLimitError('blocked',429);error.retry_after=660;raise error
    with patch.object(service,'fetch_page',limited):assert asyncio.run(service.process_one(app.state.engine,lease)) is None
    with Session(app.state.engine) as db:
        other='questions' if lease['kind']=='reviews' else 'reviews'
        # A 429 on one of them holds the other one too.
        assert (service.instant(stream(db,other).next_request_at)-now()).total_seconds()>600
        db.execute(update(Account).values(next_request_at=now()-timedelta(seconds=1)));db.commit()
    assert service.claim_job(app.state.engine) is None


def test_stock_failure_retains_last_complete_snapshot(client,monkeypatch):
    account=setup(client,monkeypatch)['wb']
    finish(capture(client,account,'stocks'),[{'nmId':123,'chrtId':1,'warehouseId':2,'warehouseName':'Synthetic warehouse','quantity':4,'inWayToClient':2,'inWayFromClient':1}])
    job_id=capture(client,account,'stocks');due();lease=service.claim_job(app.state.engine)
    async def invalid(*args,**kwargs):return [{'nmId':123,'chrtId':1,'warehouseId':2,'quantity':-1}],{'done':True},True
    with patch.object(service,'fetch_page',invalid):assert not asyncio.run(service.process_one(app.state.engine,lease))
    rows=client.get('/marketplace-work/stocks?status=all').json()['items'];assert len(rows)==3
    assert next(row['quantity'] for row in rows if row['status']=='quantity')==4
    detail=client.get('/marketplace-work/facts/'+rows[0]['id']).json();assert detail['raw']['warehouseName']=='Synthetic warehouse'
    assert client.post('/marketplace-work/jobs/'+job_id+'/retry').status_code==202


def test_mapping_requires_confirmed_unit_and_cas(client,monkeypatch):
    setup(client,monkeypatch)
    accounts=client.get('/marketplace-work/sources').json()['accounts'];account=next(row for row in accounts if row['provider']=='wb')
    finish(capture(client,account),[wb()])
    offer=client.get('/marketplace-work/offers').json()['items'][0]
    assert offer['sku_id'] is None and offer['suggestions']
    sku=client.get('/catalog-page?limit=25').json()['items'][0]
    body={'version':offer['version'],'sku_id':sku['id'],'sku_version':sku['version'],'packaging':'multipack','unit_factor':6}
    assert client.put('/marketplace-work/offers/'+offer['id']+'/mapping',json=body).status_code==200
    assert client.put('/marketplace-work/offers/'+offer['id']+'/mapping',json=body).status_code==409
    with Session(app.state.engine) as db:
        assert db.get(Offer,offer['id']).unit_factor==6
        assert db.scalar(select(Task.status).where(Task.source=='marketplace_mapping'))=='done'


def test_coverage_uses_available_stock_and_complete_sales_and_deduplicates_cases(client,monkeypatch):
    account=setup(client,monkeypatch)['wb']
    end=service.legacy.today()-timedelta(days=1);start=end-timedelta(days=27)
    row={**wb(),'date':str(end)+'T10:00:00','lastChangeDate':str(end)+'T11:00:00'}
    finish(capture(client,account,since=start,until=end),[row])
    raw={'nmId':123,'chrtId':1,'warehouseId':2,'quantity':0,'inWayToClient':100,'inWayFromClient':10}
    finish(capture(client,account,'stocks'),[raw])
    finish(capture(client,account,'stocks'),[raw])
    with Session(app.state.engine) as db:
        values=service.stock_indicators(db,'demo',[account['id']])[account['id'],'123']
        assert values['available']==0 and values['coverage_days']=='0.0' and values['risk']=='depleted'
        # Stock-out tasks are owned by automation rule S2, not the capture step.
        assert db.scalar(select(func.count()).select_from(Task).where(Task.source=='marketplace_stockout'))==0
        db.execute(update(Fact).where(Fact.kind=='stocks').values(updated_at=now()-timedelta(hours=3)))
        db.commit()
        values=service.stock_indicators(db,'demo',[account['id']])[account['id'],'123']
        assert values['coverage_days'] is None and values['risk']=='unknown'


def test_incomplete_sales_never_produce_confident_coverage_or_stockout(client,monkeypatch):
    account=setup(client,monkeypatch)['wb'];finish(capture(client,account),[wb()])
    finish(capture(client,account,'stocks'),[{'nmId':123,'chrtId':1,'warehouseId':2,'quantity':0}])
    row=client.get('/marketplace-work/stocks').json()['items'][0]
    assert row['coverage']['coverage_days'] is None and row['coverage']['risk']=='unknown'
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Task).where(Task.source=='marketplace_stockout'))==0


def expense(account_id=None, amount='10.25', source='cost-a', complete=None, sku_id=None, sales_total=None):
    return {'source_key':source,'source_note':'Synthetic confirmed period documents','since':str(DAY),'until':str(DAY),'account_id':account_id,'control_total':amount,
        'complete_components':complete or [],'sales_control_total':sales_total,
        'rows':[{'source_id':source,'day':str(DAY),'category':'cost' if account_id else 'overhead','amount':amount,'sku_id':sku_id}]}


def test_cost_preview_control_totals_confirmation_and_duplicates(client,monkeypatch):
    account=setup(client,monkeypatch)['wb']
    bad=expense(account['id']);bad['control_total']='11.00'
    assert client.post('/marketplace-work/expense-imports/preview',json=bad).status_code==422
    draft=client.post('/marketplace-work/expense-imports/preview',json=expense(account['id'])).json()
    report=client.get('/marketplace-work/profit',params={'since':str(DAY),'until':str(DAY)}).json()
    assert report['expenses']=='0.00' and report['profit'] is None
    path='/marketplace-work/expense-imports/'+draft['id']+'/confirm'
    assert client.post(path,json={'version':1}).status_code==200
    assert client.post(path,json={'version':1}).json()['replayed'] is True
    detail=client.get('/marketplace-work/expense-imports/page',params={'since':str(DAY),'until':str(DAY),'account_id':account['id']}).json()
    assert len(detail['items'])==1 and detail['items'][0]['period_total']=='10.25'
    assert detail['items'][0]['status']=='confirmed' and detail['has_more'] is False
    duplicate=expense(account['id'],source='another-batch');duplicate['rows'][0]['source_id']='cost-a'
    draft2=client.post('/marketplace-work/expense-imports/preview',json=duplicate).json()
    assert client.post('/marketplace-work/expense-imports/'+draft2['id']+'/confirm',json={'version':1}).status_code==409
    with Session(app.state.engine) as db:
        with pytest.raises(Exception): db.execute(update(ExpenseImport).where(ExpenseImport.id==draft['id']).values(source_note='Tampered'));db.commit()
        db.rollback()


def test_unknown_costs_never_become_zero_profit_and_corrections_invalidate_reconciliation(client,monkeypatch):
    accounts=setup(client,monkeypatch);wb_account=accounts['wb'];ozon_account=accounts['ozon']
    finish(capture(client,wb_account),[wb()]);finish(capture(client,ozon_account),[])
    offer=client.get('/marketplace-work/offers').json()['items'][0];sku=client.get('/catalog-page?limit=25').json()['items'][0]
    assert client.put('/marketplace-work/offers/'+offer['id']+'/mapping',json={'version':1,'sku_id':sku['id'],'sku_version':sku['version'],'unit_factor':1,'packaging':'product'}).status_code==200
    for account, value, control in [(wb_account,'10.25','100.25'),(ozon_account,'0.00','0.00')]:
        body=expense(account['id'],amount=value,source=account['provider'],complete=list(set(service.EXPENSES)-{'tax','overhead'}),sku_id=sku['id'],sales_total=control)
        draft=client.post('/marketplace-work/expense-imports/preview',json=body).json()
        response=client.post('/marketplace-work/expense-imports/'+draft['id']+'/confirm',json={'version':1});assert response.status_code==200,response.text
    body=expense(amount='5.00',source='organization',complete=['tax','overhead'])
    draft=client.post('/marketplace-work/expense-imports/preview',json=body).json();assert client.post('/marketplace-work/expense-imports/'+draft['id']+'/confirm',json={'version':1}).status_code==200
    report=client.get('/marketplace-work/profit',params={'since':str(DAY),'until':str(DAY)}).json()
    assert report['profit']=='85.00',report
    finish(capture(client,wb_account),[wb('200.25')])
    updated=client.get('/marketplace-work/profit',params={'since':str(DAY),'until':str(DAY)}).json()
    assert updated['profit'] is None and any(gap['kind']=='reconciliation' for gap in updated['gaps'])


def test_finance_raw_keeps_unknown_categories_and_tenant_boundary(client,monkeypatch):
    account=setup(client,monkeypatch)['ozon']
    finish(capture(client,account,'finance'),[{'accrual_id':1,'date':str(DAY),'posting':None,'total_amount':{'amount':'-9.00','currency':'RUB'},'new_category':'Unknown'}])
    with Session(app.state.engine) as db:
        fact=db.scalar(select(Fact).where(Fact.kind=='finance'));assert fact.category=='unclassified' and fact.amount is None
        assert fact.raw['new_category']=='Unknown'
    login(client,'marketplace_manager');assert client.get('/marketplace-work/facts/'+fact.id).status_code==403
    login(client)
    monkeypatch.setenv('MARKETPLACE_TENANT_ID','foreign')
    assert client.get('/marketplace-work/sources').status_code==403


def test_csv_import_uses_real_catalog_and_preserves_cents(client,monkeypatch):
    account=setup(client,monkeypatch)['wb']
    body={'csv_text':'source_id;day;category;amount;sku_code\n1;2026-10-10;cost;10,25;ST-001\n2;2026-10-10;logistics;0,01;ST-001\n',
        'source_note':'Synthetic statement','since':str(DAY),'until':str(DAY),'account_id':account['id'],'control_total':'10.26'}
    response=client.post('/marketplace-work/expense-imports/csv-preview',json=body)
    assert response.status_code==201,response.text
    assert response.json()['payload']['control_total']=='10.26'
    body['csv_text']=body['csv_text'].replace('ST-001','NONEXISTENT')
    assert client.post('/marketplace-work/expense-imports/csv-preview',json=body).status_code==422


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


def test_basic_wb_schedule_cannot_be_configured_more_often(client,monkeypatch):
    import base64,json
    account=setup(client,monkeypatch)['wb']
    payload=base64.urlsafe_b64encode(json.dumps({'acc':1}).encode()).decode().rstrip('=')
    monkeypatch.setenv('WB_API_TOKEN','header.'+payload+'.signature')
    stream=next(stream for stream in account['streams'] if stream['kind']=='sales')
    body={'version':stream['version'],'enabled':True,'interval_minutes':60}
    assert client.put('/marketplace-work/streams/'+stream['id'],json=body).status_code==422
    body['interval_minutes']=121
    assert client.put('/marketplace-work/streams/'+stream['id'],json=body).status_code==200


def test_cron_and_worker_do_not_overlap_one_account(client,monkeypatch):
    account=setup(client,monkeypatch)['wb']
    first=capture(client,account)
    capture(client,account,'catalog')
    due();lease=service.claim_job(app.state.engine);assert lease['id']==first
    # Even if the short account interval has elapsed, the request lease fences
    # a second process until this account's current page finishes.
    with Session(app.state.engine) as db:
        db.execute(update(Account).values(next_request_at=now()-timedelta(seconds=1)));db.commit()
    assert service.claim_job(app.state.engine) is None


def test_success_cooldown_applies_to_next_manual_job(client,monkeypatch):
    account=setup(client,monkeypatch)['wb'];finish(capture(client,account),[wb()])
    identity=capture(client,account)
    with Session(app.state.engine) as db:
        db.execute(update(Account).values(next_request_at=now()-timedelta(seconds=1)))
        db.execute(update(Job).where(Job.id==identity).values(next_attempt_at=now()-timedelta(seconds=1)));db.commit()
    assert service.claim_job(app.state.engine) is None
    source=client.get('/marketplace-reports',params={'since':str(DAY),'until':str(DAY)}).json()['sources'][0]
    assert source['next_retry_at'].endswith('+00:00')


def test_wb_scheduler_loads_whole_missing_history_in_one_job(client,monkeypatch):
    account=setup(client,monkeypatch)['wb'];monkeypatch.setattr(service.legacy,'today',lambda:DAY)
    with Session(app.state.engine) as db:
        stream=db.scalar(select(Stream).where(Stream.account_id==account['id'],Stream.kind=='sales'))
        stream.enabled=True;stream.next_run_at=now()-timedelta(seconds=1);db.commit()
        service.schedule(db);db.commit();service.schedule(db);db.commit()
        jobs=db.scalars(select(Job)).all()
        assert len(jobs)==1 and jobs[0].since==DAY-timedelta(days=89) and jobs[0].until==DAY


def test_access_error_schedules_next_probe_after_one_day(client,monkeypatch):
    account=setup(client,monkeypatch)['wb'];identity=capture(client,account,'finance');due()
    lease=service.claim_job(app.state.engine)
    async def forbidden(*args):raise AuthError('authentication_or_scope_failed',403)
    with patch.object(service,'fetch_page',forbidden):assert not asyncio.run(service.process_one(app.state.engine,lease))
    with Session(app.state.engine) as db:
        job=db.get(Job,identity);stream=db.get(Stream,job.stream_id)
        assert job.status=='failed' and (service.instant(stream.next_run_at)-now()).total_seconds()>86000


def test_cron_enable_is_idempotent_and_retains_source_cooldown(client,monkeypatch):
    from apps.worker.marketplace_cron import enable_schedules
    account=setup(client,monkeypatch)['wb'];identity=capture(client,account)
    deadline=now()+timedelta(hours=2)
    with Session(app.state.engine) as db:
        stream=db.scalar(select(Stream).where(Stream.account_id==account['id'],Stream.kind=='sales'))
        stream.next_request_at=deadline;db.commit()
    enable_schedules(app.state.engine)
    with Session(app.state.engine) as db:
        versions={stream.id:stream.version for stream in db.scalars(select(Stream))}
        from apps.api.connectors.marketplace_work import CONTRACTS
        kinds={(a.provider,s.kind):s.enabled for s,a in db.execute(select(Stream,Account).join(Account,Account.id==Stream.account_id))}
        from apps.api.connectors.ozon_readonly import FIRST_CAPTURE_REQUIRED
        from apps.worker.marketplace_cron import OPT_IN
        assert all(on==((p,k) in CONTRACTS and k not in OPT_IN and not (p=="ozon" and k in FIRST_CAPTURE_REQUIRED)) for (p,k),on in kinds.items())
        assert not kinds['ozon','reviews']
        assert service.instant(db.get(Job,identity).next_attempt_at)>=deadline
    enable_schedules(app.state.engine)
    with Session(app.state.engine) as db:assert versions=={stream.id:stream.version for stream in db.scalars(select(Stream))}


def test_cron_enable_keeps_owner_paused_streams_off(client,monkeypatch):
    from apps.worker.marketplace_cron import enable_schedules
    setup(client,monkeypatch);monkeypatch.setenv('MARKETPLACE_PAUSED_STREAMS','wb:finance, ozon:orders')
    enable_schedules(app.state.engine)
    with Session(app.state.engine) as db:
        kinds={(a.provider,s.kind):s.enabled for s,a in db.execute(select(Stream,Account).join(Account,Account.id==Stream.account_id))}
    assert not kinds['wb','finance'] and not kinds['ozon','orders'] and kinds['wb','sales'] and kinds['ozon','finance']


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


def test_stored_response_is_reprocessed_without_new_request(client,monkeypatch):
    account=setup(client,monkeypatch)['wb'];identity=capture(client,account);due()
    calls=[]
    async def source(*args):calls.append(args);return [wb()],{'cursor':str(DAY)},True
    def broken(*args):raise ResponseError('synthetic_processing_bug')
    lease=service.claim_job(app.state.engine)
    with patch.object(service,'fetch_page',source),patch.object(service,'finish_capture',broken):
        assert not asyncio.run(service.process_one(app.state.engine,lease))
    with Session(app.state.engine) as db:
        job=db.get(Job,identity)
        assert job.status=='failed' and job.pages==1 and job.checkpoint['fetched'] and 'synthetic_processing_bug' in job.error
        # The source is still cooling down after the original request.
        db.execute(update(Stream).values(next_request_at=now()+timedelta(hours=2)));db.commit()
    assert client.post('/marketplace-work/jobs/'+identity+'/retry').status_code==202
    lease=service.claim_job(app.state.engine)
    assert lease and lease['id']==identity
    with patch.object(service,'fetch_page',source):assert asyncio.run(service.process_one(app.state.engine,lease))
    assert len(calls)==1
    with Session(app.state.engine) as db:
        assert db.get(Job,identity).status=='done'
        assert db.scalar(select(func.count()).select_from(Fact).where(Fact.kind=='sales'))==1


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


def test_content_audit_checks_wb_cards(client,monkeypatch):
    from apps.api.services import content_v2
    monkeypatch.setattr(content_v2,'moscow_today',lambda:DAY)
    accounts=setup(client,monkeypatch)
    full=[{'name':n,'value':v} for n,v in (('Состав',['вода']),('Срок годности',['12 месяцев']),('Вес товара без упаковки (г)',300),('Энергетическая ценность калории (на 100 гр.)',120),
        ('Пищевая ценность белки',1),('Пищевая ценность жиры',2),('Пищевая ценность углеводы',3),('Номер декларации соответствия',['ЕАЭС N RU Д-RU']),('Дата окончания действия сертификата/декларации',['2026-11-01']))]
    good={'nmID':1,'vendorCode':'A','title':'Хорошая','subjectName':'Зефир','photos':[{'c246x328':'https://img/1.webp'}]*6,'description':'х'*1200,'characteristics':full,'dimensions':{'isValid':True},'sizes':[]}
    bad={'nmID':2,'vendorCode':'B','title':'Плохая','subjectName':'Мармелад','photos':[{}]*2,'description':'коротко','characteristics':full[:2],'dimensions':{'isValid':False},
         'documents':{'overallVerdict':{'reason':'documents_missing'}},'sizes':[]}
    water={**good,'nmID':3,'title':'Вода','subjectName':'Вода питьевая','characteristics':[c for c in full if 'ценность' not in c['name']]}
    finish(capture(client,accounts['wb'],'catalog'),[good,bad,water])
    data=client.get('/v2/products/content-audit').json()
    by={i['external_id']:i for i in data['items']}
    assert data['cards']==3 and data['items'][0]['external_id']=='2' and data['providers']['wb']['cards']==3 and data['providers']['ozon']['cards']==0
    assert {x['code'] for x in by['1']['issues']}=={'no_video','declaration_expiring'} and by['1']['photo_url']=='https://img/1.webp'
    codes={x['code']:x for x in by['2']['issues']}
    assert set(codes)=={'few_photos','short_description','missing_fields','documents','dimensions','no_video'} and by['2']['errors']==2
    assert codes['missing_fields']['detail']=='Вес или объём, Калорийность, Белки, жиры, углеводы, Номер декларации'
    # Water has no nutrition facts to fill.
    assert {x['code'] for x in by['3']['issues']}=={'no_video','declaration_expiring'}
    assert data['summary']['documents']==1 and data['clean']==0
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    from apps.api.services.workspace_signals import run
    with Session(app.state.engine) as db:
        rule=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S9'));rule.mode='active';db.flush()
        # Problems group by type; short descriptions without sales stay out.
        assert run(db,rule)['created']==2
        grouped=list(db.scalars(select(Task).where(Task.source=='v2.s9')))
        assert {t.object_ref for t in grouped}=={'issue:wb:documents','issue:wb:dimensions'}
        labels=' '.join(row['label'] for task in grouped for row in task.sla_snapshot['signal_group']['items'])
        assert 'WB 2' in labels and 'WB не принял документы' in labels and 'Габариты' in labels and 'описание' not in labels
        db.rollback()
    login(client,'buyer');assert client.get('/v2/products/content-audit').status_code==403


def test_content_audit_checks_ozon_cards(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    def attrs(**values):return [{'id':k,'complex_id':0,'values':[{'dictionary_value_id':0,'value':v}]} for k,v in values.items()]
    food={8050:'вода, сахар',7578:'365',4383:'300',7609:'120',7584:'1',7585:'2',7586:'3'}
    listing=[{'id':10,'sku':101,'offer_id':'A','name':'Хорошая','images':['i']*6,'primary_image':['p'],'statuses':{'moderate_status':'approved','validation_status':'success'},'errors':[],'sources':[{'sku':101}]},
             {'id':20,'sku':202,'offer_id':'B','name':'Плохая','images':[],'primary_image':[],'statuses':{'moderate_status':'declined','status_name':'Не прошёл модерацию'},
              'errors':[{'code':'x','level':'ERROR_LEVEL_ERROR','texts':{'short_description':'Неверная категория'}}],'sources':[{'sku':202}]},
             {'id':30,'sku':303,'offer_id':'C','name':'Вода питьевая','images':['i']*2,'primary_image':['p'],'statuses':{},'errors':[],'sources':[{'sku':303}]},
             {'id':40,'sku':404,'offer_id':'D','name':'В архиве','is_archived':True,'images':[],'statuses':{},'errors':[],'sources':[{'sku':404}]}]
    size={'height':10,'depth':10,'width':10,'weight':300}
    content=[{'id':10,'sku':101,'images':['i']*6,'primary_image':'p','attributes':attrs(**{str(k):v for k,v in food.items()},**{'4191':'<p>'+'х'*1200+'</p>'}),
              'complex_attributes':[{'id':21841,'values':[{'value':'v'}]}],**size},
             {'id':20,'sku':202,'images':[],'attributes':attrs(**{'4191':'коротко','8050':'вода'}),'complex_attributes':[],'height':0,'depth':0,'width':0,'weight':0},
             {'id':30,'sku':303,'images':['i']*2,'primary_image':'p','attributes':attrs(**{'8050':'вода','7578':'365','8163':'500','11254':'{}'}),'complex_attributes':[],**size}]
    for row in content:row['attributes']=[{**a,'id':int(a['id'])} for a in row['attributes']]
    scores=[{'sku':202,'rating':12,'groups':[{'key':'media','name':'Медиа','rating':10,'weight':45,'improve_attributes':[{'id':4195,'name':'Изображения'}]},
                                            {'key':'text','name':'Текстовое описание','rating':0,'weight':25,'improve_attributes':[{'id':4191,'name':'Аннотация'}]}]},
            {'sku':101,'rating':90,'groups':[]}]
    finish(capture(client,accounts['ozon'],'catalog'),listing+content+scores)
    with Session(app.state.engine) as db:
        # Content rows are not catalog offers.
        assert sorted(db.scalars(select(Offer.external_sku).where(Offer.account_id==accounts['ozon']['id'])))==['101','202','303','404']
    data=client.get('/v2/products/content-audit').json()
    by={i['external_id']:i for i in data['items']}
    assert set(by)=={'101','202','303'} and {k:v for k,v in data['providers']['ozon'].items() if k!='loaded_at'}=={'cards':3,'clean':1,'content_rating':51.0,'low_rating':1}
    assert by['303']['content_rating'] is None and by['202']['content_rating']['rating']==12
    assert by['202']['content_rating']['groups'][0]=={'key':'media','name':'Медиа','rating':10,'weight':45,'improve':['Изображения'],'gain':40.5}
    assert by['101']['issues']==[] and by['101']['photos']==7 and by['101']['video'] and by['101']['url']=='https://www.ozon.ru/product/101/' and by['101']['ref']=='ozon:'+accounts['ozon']['id']+':101'
    codes={x['code']:x for x in by['202']['issues']}
    assert set(codes)=={'no_photos','short_description','missing_fields','moderation','dimensions','no_video'}
    assert codes['moderation']['detail']=='Не прошёл модерацию; Неверная категория' and codes['missing_fields']['detail']=='Срок годности, Вес или объём, Калорийность, Белки, жиры, углеводы'
    # Water needs no nutrition facts; rich content stands in for the description.
    assert {x['code'] for x in by['303']['issues']}=={'few_photos','no_video'}
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    from apps.api.services.workspace_signals import run
    with Session(app.state.engine) as db:
        rule=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S9'));rule.mode='active';db.flush()
        assert run(db,rule)['created']==2
        grouped=list(db.scalars(select(Task).where(Task.source=='v2.s9')))
        assert {t.object_ref for t in grouped}=={'issue:ozon:moderation','issue:ozon:dimensions'}
        labels=' '.join(row['label'] for task in grouped for row in task.sla_snapshot['signal_group']['items'])
        assert 'OZON 202' in labels and 'Ozon не пропустил карточку' in labels
        db.rollback()


def test_product_content_documents_and_content_task(client,monkeypatch):
    from apps.api.services import content_v2
    monkeypatch.setattr(content_v2,'moscow_today',lambda:DAY)
    accounts=setup(client,monkeypatch)
    soon=(DAY+timedelta(days=30)).strftime('%d.%m.%Y')
    chars=[{'name':n,'value':v} for n,v in (('Состав',['вода']),('Срок годности',['12 месяцев']),('Номер декларации соответствия',['ЕАЭС N RU Д-1']),
        ('Дата регистрации сертификата/декларации',['01.02.2026']),('Дата окончания действия сертификата/декларации',[soon]))]
    card={'nmID':7,'vendorCode':'ST-7','title':'Зефир','subjectName':'Зефир','photos':[{}]*2,'description':'х'*1200,'characteristics':chars,
          'documents':{'overallVerdict':{'status':1,'reason':''}},'sizes':[]}
    finish(capture(client,accounts['wb'],'catalog'),[card])
    item=client.get('/v2/products/content-audit').json()['items'][0]
    sku=item['sku_id'];assert sku and item['task_ref']==sku+':wb:'+accounts['wb']['id']+':7'
    # WB writes declaration dates as dd.mm.yyyy.
    assert {x['code'] for x in item['issues']}>={'few_photos','missing_fields','declaration_expiring'}
    data=client.get('/v2/products/'+sku+'/content').json()
    facts={f['label']:f['value'] for f in data['cards'][0]['facts']}
    assert len(data['cards'])==1 and facts['Состав']=='вода' and facts['Калорийность на 100 г'] is None and data['cards'][0]['task'] is None
    docs=client.get('/v2/products/'+sku+'/documents').json()
    assert docs['declarations'][0]|{'cards':None}=={'number':'ЕАЭС N RU Д-1','registered':'2026-02-01','until':str(DAY+timedelta(days=30)),'expired':False,'expiring':True,'verdict':'документы приняты','cards':None}
    result=client.post('/v2/products/content/task',json={'ref':item['task_ref'],'role':'designer','note':''})
    assert result.status_code==200,result.text
    body=result.json();assert body['external_writes']==0 and body['role']=='designer' and body['title'].startswith('Контент WB 7 · Зефир: Мало фото')
    # The same card again: the open task is reused and handed to another role.
    again=client.post('/v2/products/content/task',json={'ref':item['task_ref'],'role':'product_manager','note':'заполнить КБЖУ'}).json()
    assert again['task_id']==body['task_id'] and again['role']=='product_manager' and again['title']=='Контент WB 7 · Зефир: заполнить КБЖУ'
    assert client.get('/v2/products/'+sku+'/content').json()['cards'][0]['task']['id']==body['task_id']
    assert client.post('/v2/products/content/task',json={'ref':'nope:wb:1','role':'designer'}).status_code==404
    login(client,'marketplace_manager')
    assert client.post('/v2/products/content/task',json={'ref':item['task_ref']}).status_code==403
    assert client.get('/v2/products/'+sku+'/content').status_code==403 and client.get('/v2/products/'+sku+'/documents').status_code==200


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


@pytest.mark.parametrize('inside_job', [False, True])
def test_marketplace_worker_logs_only_exception_type_and_location(client, monkeypatch, caplog, inside_job):
    def failing_stage(*_):
        raise RuntimeError('private fixture credential')

    if inside_job:
        account = setup(client, monkeypatch)['wb']
        capture(client, account)
        due()

        async def failed_fetch(*_args, **_kwargs):
            failing_stage()

        monkeypatch.setattr(service, 'fetch_page', failed_fetch)
        assert service.tick(app.state.engine)['retried'] == 1
    else:
        monkeypatch.setattr(service, 'claim_job', failing_stage)
        with pytest.raises(RuntimeError):
            service.tick(app.state.engine)

    assert 'RuntimeError at test_marketplace_work.py:' in caplog.text
    assert 'private fixture credential' not in caplog.text
    assert 'Traceback' not in caplog.text
