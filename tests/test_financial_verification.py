"""Financial checks replay vendor facts, retain decisions and use the existing queue."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from apps.api.pnl_models import PnlMonth
from apps.api.pnl_validation_models import PnlValidationRun, MarketplaceNormalizationRun
from apps.api.workspace_models import OutboxEvent
from apps.api.services import marketplace_normalization as normalization, pnl_validation
from apps.api.services.marketplace_work import digest, save_fact
from apps.api.services.yandex_market import sales_records, SALES_NORMALIZER_VERSION
from apps.api.services.event_worker import operations_delivery_tick
from test_api import client, login


def fixture_fact(db, *, returned=False, tenant='demo'):
    raw = {'_sheet': 'returned' if returned else 'delivered', '_campaign_id': 100, 'orderId': 200,
        'yourSku': 'fixture', 'deliveryDate': '2026-09-10', 'returnWarehouseOrScAcceptDate': '2026-09-10',
        'deliveredCount': 2, 'returnedCount': 2, 'deliveredPriceSumWithVatAndDiscounts': '100.00',
        'returnPriceSumWithVatAndDiscounts': '100.00', 'shopMarketplaceDiscount': '10.00', 'yandexPlusDiscount': '5.00'}
    account = Account(tenant_id=tenant, provider='ym', account_key=uuid4().hex, label='Fixture', secret_ref='fixture')
    db.add(account); db.flush()
    key, record, _ = next(sales_records([raw], date(2026,9,1), date(2026,9,30)))
    fact = Fact(tenant_id=tenant, account_id=account.id, kind='sales', source_id=key, external_sku='fixture', day=date(2026,9,10),
        category=record['kind'], amount=Decimal('-100.00' if returned else '100.00'), quantity=-2 if returned else 2,
        raw=raw, payload_hash=digest(raw), job_id='fixture')
    db.add(fact); db.flush()
    return fact


def test_replay_corrects_compensated_sales_and_returns_and_is_idempotent(client):
    login(client)
    with Session(app.state.engine) as db:
        fact = fixture_fact(db); returned = fixture_fact(db, returned=True)
        ids = [fact.id,returned.id]; raw_hashes = [fact.payload_hash,returned.payload_hash]
        # A closed report and manual settings are separate evidence.
        book = PnlMonth(tenant_id='demo',month=date(2026,9,1),status='closed',settings={'manual':'preserve'},closed_snapshot={'value':'frozen'})
        db.add(book);db.commit()
        preview=normalization.preview(db,'demo',date(2026,9,1),date(2026,9,30))
        assert preview['summary']['stale_rows']==2 and preview['summary']['delta']=='0.00'
        user={'id':'fixture','tenant_id':'demo'}
        result=normalization.apply(db,user,date(2026,9,1),date(2026,9,30),preview['preview_hash']);db.commit()
        assert not result['replayed']
        assert normalization.apply(db,user,date(2026,9,1),date(2026,9,30),preview['preview_hash'])['replayed']
        assert [db.get(Fact,id).amount for id in ids]==[Decimal('130'),Decimal('-130')]
        assert [db.get(Fact,id).payload_hash for id in ids]==raw_hashes
        assert all(db.get(Fact,id).normalizer_version==SALES_NORMALIZER_VERSION for id in ids)
        assert book.closed_snapshot=={'value':'frozen'} and book.settings=={'manual':'preserve'}
        assert normalization.status(db,'demo',date(2026,9,1),date(2026,9,30))['stale_rows']==0
        assert db.scalar(select(func.count()).select_from(MarketplaceNormalizationRun))==1
    with pytest.raises(Exception):
        with app.state.engine.begin() as db:db.execute(text("UPDATE marketplace_normalization_runs SET normalizer='changed'"))


def test_preview_conflict_and_invalid_raw_never_apply(client):
    login(client)
    with Session(app.state.engine) as db:
        fact=fixture_fact(db);db.commit()
        preview=normalization.preview(db,'demo',fact.day,fact.day)
        fact.revision+=1;db.commit()
        with pytest.raises(HTTPException) as error:normalization.apply(db,{'id':'x','tenant_id':'demo'},fact.day,fact.day,preview['preview_hash'])
        assert error.value.status_code==409
        assert fact.amount==100
        fact.payload_hash='a'*64;db.commit()
        bad=normalization.preview(db,'demo',fact.day,fact.day)
        assert bad['summary']['errors'][0]['code']=='raw_hash_mismatch'
        with pytest.raises(HTTPException) as error:normalization.apply(db,{'id':'x','tenant_id':'demo'},fact.day,fact.day,bad['preview_hash'])
        assert error.value.status_code==422


def test_capture_revision_changes_on_parser_output_without_new_raw(client):
    from types import SimpleNamespace
    login(client)
    with Session(app.state.engine) as db:
        fact=fixture_fact(db);db.commit()
        job=SimpleNamespace(tenant_id='demo',account_id=fact.account_id,kind='sales',id='next-job')
        args=(db,job,fact.source_id,fact.external_sku,fact.day,fact.category,Decimal('130.00'),fact.quantity,fact.raw)
        save_fact(*args,normalizer_version=SALES_NORMALIZER_VERSION);db.flush()
        assert fact.revision==2
        save_fact(*args,normalizer_version=SALES_NORMALIZER_VERSION);db.flush()
        assert fact.revision==2


@pytest.mark.parametrize('returned,amount',[(False,'100.000'),(True,'0.000')])
def test_replay_canonicalizes_extra_decimal_places_and_signed_zero(client,returned,amount):
    login(client)
    with Session(app.state.engine) as db:
        fact=fixture_fact(db,returned=returned)
        total_key='returnPriceSumWithVatAndDiscounts' if returned else 'deliveredPriceSumWithVatAndDiscounts'
        fact.raw={**fact.raw,total_key:amount,'shopMarketplaceDiscount':'0','yandexPlusDiscount':'0'}
        fact.payload_hash=digest(fact.raw);fact.amount=Decimal(amount);db.commit()
        preview=normalization.preview(db,'demo',fact.day,fact.day)
        revision=fact.revision
        normalization.apply(db,{'tenant_id':'demo','id':'fixture'},fact.day,fact.day,preview['preview_hash']);db.commit()
        assert normalization.status(db,'demo',fact.day,fact.day)['stale_rows']==0
        assert normalization.preview(db,'demo',fact.day,fact.day)['changes']==[]
        assert db.get(Fact,fact.id).revision==revision


def test_automatic_validation_scan_is_bounded_and_does_not_requeue_unchanged_basis(client):
    login(client)
    clock=now()
    with Session(app.state.engine) as db:
        fact=fixture_fact(db);fact.day=clock.date();db.commit()
    first=pnl_validation.tick(app.state.engine,clock)
    assert first['failed']==0 and first['checked']==1 and first['queued']==1
    assert pnl_validation.tick(app.state.engine,clock+timedelta(seconds=15))=={'checked':0,'queued':0,'failed':0}
    assert operations_delivery_tick(app.state.engine)['failed']==0
    again=pnl_validation.tick(app.state.engine,clock+timedelta(minutes=11))
    assert again['failed']==0 and again['checked']==1 and again['queued']==0
    assert pnl_validation.tick(app.state.engine,clock+timedelta(minutes=11,seconds=15))['checked']==0


def test_validation_queue_history_is_aggregate_immutable_and_does_not_save_pnl(client):
    login(client)
    path='/pnl/2026-09'
    response=client.post(path+'/validate');assert response.status_code==202,response.text
    queued=response.json();assert queued['state']=='queued'
    assert client.post(path+'/validate').json()['id']==queued['id']
    pending=client.get(path+'/validations').json()['items']
    assert len(pending)==1 and pending[0]['state']=='queued' and pending[0]['id']==queued['id']
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(PnlMonth))==0
    delivered=operations_delivery_tick(app.state.engine);assert delivered['failed']==0
    items=client.get(path+'/validations').json()['items'];assert len(items)==1
    assert items[0]['state']=='needs_review' and not items[0]['stale']
    assert set(items[0]['checks']['axes'])=={'sources','review','reconciliation','closure'}
    assert client.post(path+'/validate').json()['id']==items[0]['id']
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(PnlValidationRun))==1
        assert db.scalar(select(func.count()).select_from(PnlMonth))==0
    with pytest.raises(Exception):
        with app.state.engine.begin() as db:db.execute(text("DELETE FROM pnl_validation_runs"))


def test_fingerprint_ignores_clock_but_tracks_decisions():
    report={'month':'2026-09','version':0,'status':'draft','settings':{},'rows':[], 'blockers':[], 'source_hash':'one','as_of':'2026-11-01'}
    old=pnl_validation.fingerprint(report)
    report.update(source_hash='two',as_of='2026-11-02')
    assert pnl_validation.fingerprint(report)==old
    report['settings']={'tax_regime':'approved'}
    assert pnl_validation.fingerprint(report)!=old


def test_validation_and_replay_access_and_tenant_isolation(client):
    login(client,'buyer')
    assert client.post('/pnl/2026-09/validate').status_code==403
    assert client.get('/pnl/2026-09/validations').status_code==403
    login(client,'finance')
    body={'since':'2026-09-01','until':'2026-09-30'}
    assert client.post('/pnl/source-normalization/preview',json=body).status_code==403
    login(client)
    with Session(app.state.engine) as db:
        fixture_fact(db,tenant='other');db.commit()
    response=client.post('/pnl/source-normalization/preview',json=body)
    assert response.status_code==200,response.text
    assert response.json()['summary']['checked_rows']==0
    assert client.post('/pnl/source-normalization/apply',json=body).status_code==422
