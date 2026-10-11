from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import json
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import Session
from apps.api.models import Base,SKU,Audit
from apps.api.workspace_models import ProductPolicy,OutboxEvent,ExternalChange
from apps.api.calendar_models import BusinessCalendar
from apps.api.price_economics_models import PriceEconomicsPolicy,PriceRecommendationEvidence
from apps.api.services import price_economics as service

AT=datetime(2026,6,20,22,tzinfo=timezone.utc)
USER={'id':'head','tenant_id':'one','roles':['head']}


def config(**changes):return service.PolicyInput.model_validate({'version':0,'fees_pct':'10.0000','ad_pct':'5.0000','logistics_per_unit':'0.00','fee_source_ref':'Manual fee source','ad_source_ref':'Manual ad source','logistics_source_ref':'Manual logistics source','cost_source_ref':'Registered SKU cost reference','effective_from':'2026-06-01',**changes})


@pytest.fixture
def economics():
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for tenant in ('one','two'):
            db.add(SKU(id=tenant,tenant_id=tenant,code='ECONOMICS',name='Synthetic price SKU',category='A',price=100,cost=Decimal('65.00'),stock=1,status='active'))
            db.add(ProductPolicy(tenant_id=tenant,sku_id=tenant,price_floor=Decimal('80.00'),price_ceiling=Decimal('200.00'),min_margin_pct=20,max_price_step_pct=10))
        db.commit()
    yield engine
    engine.dispose()


def pure(cost='65.00',**changes):
    return {'sku':{'status':'active','cost':cost,'price':'100.00'},'economics_policy':{'effective_from':'2026-01-01','effective_until':None,'fees_pct':'10.0000','ad_pct':'5.0000','logistics_per_unit':'0.00'},'product_thresholds':{'min_margin_pct':'20.00','price_floor':'80.00','price_ceiling':'200.00','max_price_step_pct':'10.00'},**changes}


def test_exact_minimum_margin_round_up_and_corridor():
    snapshot=pure('65.01');value=service.calculate(snapshot,date(2026,6,20))
    assert value['minimum_margin_price']=='100.02' and value['recommended_price']=='100.02'
    price=Decimal(value['recommended_price']);profit=price*Decimal('.85')-Decimal('65.01')
    assert profit/price*100>=20
    below=price-Decimal('.01');assert (below*Decimal('.85')-Decimal('65.01'))/below*100<20
    snapshot['product_thresholds']['price_floor']='110.00'
    assert service.calculate(snapshot,date(2026,6,20))['recommended_price']=='110.00'
    snapshot['product_thresholds']['price_ceiling']='99.99';snapshot['product_thresholds']['price_floor']='80.00'
    assert service.calculate(snapshot,date(2026,6,20))['reason']=='minimum_margin_price_above_ceiling'


def test_nonpositive_denominator_overflow_dates_and_zero_cost():
    snapshot=pure();snapshot['economics_policy']['fees_pct']='80.0000'
    assert service.calculate(snapshot,date(2026,6,20))['reason']=='nonpositive_margin_denominator'
    snapshot=pure('9999999999999999.99')
    assert service.calculate(snapshot,date(2026,6,20))['reason']=='required_price_money_overflow'
    snapshot=pure('0.00');assert service.calculate(snapshot,date(2026,6,20))['recommended_price']=='80.00'
    snapshot['economics_policy']['effective_from']='2027-01-01'
    assert service.calculate(snapshot,date(2026,6,20))['reason']=='rates_not_effective_yet'
    snapshot['economics_policy'].update(effective_from='2026-01-01',effective_until='2026-06-19')
    assert service.calculate(snapshot,date(2026,6,20))['reason']=='rates_expired'


def test_step_boundary_strict_and_manual_rate_precision():
    snapshot=pure();snapshot['product_thresholds']['price_floor']='110.00'
    assert service.calculate(snapshot,date(2026,6,20))['state']=='recommendation'
    snapshot['product_thresholds']['price_floor']='110.01'
    assert service.calculate(snapshot,date(2026,6,20))['state']=='approval_required'
    snapshot['economics_policy']['fees_pct']='10.0001';snapshot['product_thresholds']['price_floor']='80.00'
    assert service.calculate(snapshot,date(2026,6,20))['minimum_margin_price']=='100.01'


@pytest.mark.parametrize('bad',[True,0.1,float('nan'),Decimal('NaN'),Decimal('Infinity'),Decimal('-1'),Decimal('0.001')])
def test_exact_money_invalid(bad):
    with pytest.raises(HTTPException):service.integer(bad,100,service.MAX_CENTS)


@pytest.mark.parametrize('changes',[{'version':True},{'enabled':1},{'fees_pct':10.1},{'fees_pct':'NaN'},{'fees_pct':'10.00001'},{'ad_pct':'101'},{'logistics_per_unit':'0.001'},{'fee_source_ref':'  '},{'effective_until':'2026-05-31'}])
def test_policy_validation(changes):
    with pytest.raises(ValidationError):config(**changes)


def test_platform_separation_default_disabled_and_permissions(economics):
    with Session(economics) as db:
        first=service.set_policy(db,USER,'one','wb',config());db.commit();assert not first.enabled
        service.set_policy(db,USER,'one','ozon',config(fees_pct='20.0000'));db.commit()
        wb=service.preview(db,USER,'one','wb',AT);ozon=service.preview(db,USER,'one','ozon',AT)
        assert wb['result']['minimum_margin_price']=='100.00' and ozon['result']['minimum_margin_price']=='118.19'
        assert wb['source_snapshot']['economics_policy']['verification']=='manual_unverified'
        finance={**USER,'roles':['finance']}
        assert service.preview(db,finance,'one','wb',AT)['dry_run']
        with pytest.raises(HTTPException) as error:service.set_policy(db,finance,'one','wb',config(version=1,enabled=True))
        assert error.value.status_code==403
        db.rollback()
        with pytest.raises(HTTPException):service.preview(db,{**USER,'roles':['marketplace_manager']},'one','wb',AT)
        with pytest.raises(HTTPException):service.preview(db,USER,'two','wb',AT)
        with pytest.raises(HTTPException):service.preview(db,USER,'one','wrong',AT)
        assert db.scalar(select(func.count()).select_from(PriceRecommendationEvidence))==0


def test_record_version_source_hash_dedup_financial_privacy_and_no_price_write(economics):
    with Session(economics) as db:
        policy=service.set_policy(db,USER,'one','wb',config(enabled=True));db.commit()
        value=service.preview(db,USER,'one','wb',AT)
        body=service.RecordInput(policy_version=policy.version,preview_hash=value['preview_hash'])
        row,replayed=service.record(db,USER,'one','wb',body,AT);db.commit();assert not replayed
        assert service.record(db,USER,'one','wb',body,AT)[1];db.commit()
        assert db.scalar(select(func.count()).select_from(PriceRecommendationEvidence))==1
        assert db.get(SKU,'one').price==100
        assert db.scalar(select(func.count()).select_from(ExternalChange))==0
        assert '65.00' not in json.dumps([a.detail for a in db.scalars(select(Audit))])
        assert '65.00' not in json.dumps([a.payload for a in db.scalars(select(OutboxEvent))])
        with pytest.raises(HTTPException):service.present(db,{**USER,'roles':['marketplace_manager']},row)
        with pytest.raises(HTTPException):service.present(db,{**USER,'tenant_id':'two'},row)
        db.get(SKU,'one').cost=Decimal('66.00');db.commit()
        with pytest.raises(HTTPException) as error:service.record(db,USER,'one','wb',body,AT)
        assert error.value.status_code==409
        assert service.present(db,USER,row)['source_current'] is False
        assert row.source_snapshot['sku']['cost']=='65.00'


def test_product_actual_threshold_change_and_policy_cas(economics):
    with Session(economics) as db:
        policy=service.set_policy(db,USER,'one','wb',config(enabled=True));db.commit()
        value=service.preview(db,USER,'one','wb',AT);body=service.RecordInput(policy_version=1,preview_hash=value['preview_hash'])
        threshold=db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id=='one'));threshold.min_margin_pct=30;db.commit()
        with pytest.raises(HTTPException) as error:service.record(db,USER,'one','wb',body,AT)
        assert error.value.status_code==409
        with pytest.raises(HTTPException):service.set_policy(db,USER,'one','wb',config(version=0))
        db.rollback();service.set_policy(db,USER,'one','wb',config(version=1,enabled=True));db.commit()
        assert policy.version==2
        with pytest.raises(HTTPException):service.record(db,USER,'one','wb',body,AT)
        assert 'version' not in value['source_snapshot']['product_thresholds']


def test_business_timezone_date_and_disabled_record(economics):
    with Session(economics) as db:
        service.set_policy(db,USER,'one','wb',config());db.commit()
        value=service.preview(db,USER,'one','wb',AT)
        assert value['business_date']=='2026-06-21' and value['timezone']=='Europe/Moscow'
        with pytest.raises(HTTPException):service.record(db,USER,'one','wb',service.RecordInput(policy_version=1,preview_hash=value['preview_hash']),AT)
        db.rollback();db.add(BusinessCalendar(tenant_id='one',timezone='America/New_York'));db.commit()
        changed=service.preview(db,USER,'one','wb',AT)
        assert changed['business_date']=='2026-06-20' and changed['source_hash']!=value['source_hash']


def test_audit_rollback_and_orm_append_only(economics,monkeypatch):
    with Session(economics) as db:
        service.set_policy(db,USER,'one','wb',config(enabled=True));db.commit()
        value=service.preview(db,USER,'one','wb',AT);body=service.RecordInput(policy_version=1,preview_hash=value['preview_hash'])
        original=service.log
        def fail(*_):raise RuntimeError('Synthetic audit failure')
        monkeypatch.setattr(service,'log',fail)
        with pytest.raises(RuntimeError):service.record(db,USER,'one','wb',body,AT)
        db.rollback();assert db.scalar(select(func.count()).select_from(PriceRecommendationEvidence))==0
        assert db.scalar(select(func.count()).select_from(OutboxEvent))==0
        monkeypatch.setattr(service,'log',original)
        row,_=service.record(db,USER,'one','wb',body,AT);db.commit()
        row.state='changed'
        with pytest.raises(ValueError,match='append-only'):db.commit()
        db.rollback();db.delete(row)
        with pytest.raises(ValueError,match='append-only'):db.commit()
        db.rollback()


def test_explicit_target_is_bound_and_never_replaces_margin_floor(economics):
    assert service.calculate(pure(),date(2026,6,20),'99.99')['reason']=='requested_price_below_minimum_margin'
    assert service.calculate(pure(),date(2026,6,20),'201.00')['reason']=='requested_price_outside_corridor'
    value=service.calculate(pure(),date(2026,6,20),'125.00')
    assert value['recommended_price']=='125.00' and value['minimum_margin_price']=='100.00'
    with Session(economics) as db:
        service.set_policy(db,USER,'one','wb',config(enabled=True));db.commit()
        selected=service.preview(db,USER,'one','wb',AT,target_price='125.00')
        other=service.preview(db,USER,'one','wb',AT,target_price='126.00')
        assert selected['source_hash']!=other['source_hash']
        with pytest.raises(HTTPException) as error:
            service.record(db,USER,'one','wb',service.RecordInput(policy_version=1,preview_hash=selected['preview_hash'],target_price='126.00'),AT)
        assert error.value.status_code==409
        db.rollback()
        row,_=service.record(db,USER,'one','wb',service.RecordInput(policy_version=1,preview_hash=selected['preview_hash'],target_price='125.00'),AT)
        assert row.source_snapshot['requested_price']=='125.00' and row.result['recommended_price']=='125.00'
