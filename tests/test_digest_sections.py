from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json

import pytest
from sqlalchemy import create_engine, event, update
from sqlalchemy.orm import Session

from apps.api.models import Base, SKU
from apps.api.analytics_models import DataSourceFreshness
from apps.api.workspace_models import IntegrationAccount, ProductPolicy, Review, SalesDay
from apps.api.services.digest_sections import build_sections, redact_sections
from apps.api import security

AT=datetime(2030,1,7,9,tzinfo=timezone.utc)
START=datetime(2030,1,6,tzinfo=timezone.utc)
END=datetime(2030,1,7,tzinfo=timezone.utc)


@pytest.fixture
def db():
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            SKU(id='sku',tenant_id='a',code='A',name='A',category='A',price=Decimal('10.00'),cost=Decimal('5.00'),stock=0),
            SKU(id='foreign',tenant_id='b',code='PRIVATE',name='PRIVATE',category='A',price=Decimal('999.99'),cost=Decimal('999.99'),stock=1),
            ProductPolicy(tenant_id='a',sku_id='sku',price_floor=Decimal('11.00'),price_ceiling=Decimal('20.00'),max_drr_pct=Decimal('33.33'),lead_days=14),
            SalesDay(id='sales',tenant_id='a',sku_id='sku',channel='WB',account='main',day=date(2030,1,6),units=3,stock=777,revenue=Decimal('3.00'),ad_spend=Decimal('1.00'),clicks=4),
            IntegrationAccount(tenant_id='b',system='wb',name='main',secret_ref='PRIVATE_SECRET'),
            Review(id='review',tenant_id='a',sku_id='sku',channel='WB',source_id='source',text='PRIVATE_CUSTOMER_TEXT',draft='PRIVATE_DRAFT',rating=1,safety_flag=True,created_at=START),
            Review(id='foreign-review',tenant_id='b',sku_id='foreign',channel='WB',source_id='source',text='FOREIGN_PRIVATE',rating=1,safety_flag=True,created_at=START),
            # Corrupt foreign references may not pass a tenant-local related SKU check.
            Review(id='bad-review',tenant_id='a',sku_id='foreign',channel='WB',source_id='bad',text='CORRUPT_PRIVATE',rating=1,safety_flag=True,created_at=START),
            SalesDay(tenant_id='a',sku_id='foreign',channel='WB',account='main',day=date(2030,1,6),units=100,revenue=Decimal('999.00'),ad_spend=Decimal('999.00'),stock=100,clicks=0),
        ]);session.commit()
        yield session
    engine.dispose()


def build(db,role='head',**options):
    return build_sections(db,'a',role,START,END,AT,'UTC',**options)


def test_decimal_current_stock_account_and_privacy(db):
    data=build(db)
    ad=data['advertising']['items'][0]
    assert ad['revenue']=='3.00' and ad['ad_spend']=='1.00' and ad['drr_pct']=='33.33'
    # Compare exact unrounded ratio: 33.333... exceeds 33.33.
    assert ad['exceeded'] is True
    assert ad['account_link']=='unregistered_manual_label'
    assert data['prices']['items'][0]['price']=='10.00'
    stock=data['stock']['items'][0]
    assert stock['registered_stock']==0 and stock['average_daily_units']=='3.00' and stock['cover_days']=='0.00'
    assert data['reviews']['counts']=={'registered_in_period':1,'negative':1,'safety_flagged':1,'unresolved_signals_in_period':1}
    encoded=json.dumps(data,allow_nan=False)
    assert all(secret not in encoded for secret in ['PRIVATE','foreign','777','999.00'])
    assert json.loads(encoded)==data


def test_role_financial_denial_and_query_projection(db):
    queries=[]
    def capture(conn,cursor,statement,parameters,context,executemany):
        queries.append(statement)
    event.listen(db.get_bind(),'before_cursor_execute',capture)
    try:
        data=build(db,'buyer')
    finally:
        event.remove(db.get_bind(),'before_cursor_execute',capture)
    assert data['prices']['missing_reason']=='permission_required'
    assert data['advertising']['items']==[]
    assert data['stock']['items'][0]['average_daily_units']=='3.00'
    assert data['reviews']['counts']['negative']==1
    assert all('skus.cost' not in query and 'sales_days.revenue' not in query and 'product_policies.price_floor' not in query for query in queries)
    designer=build(db,'designer')
    assert designer['reviews']['missing_reason']=='permission_required'
    assert designer['stock']['items'][0]['coverage_state']=='permission_required'


def test_zero_revenue_sales_and_no_source_are_distinct(db):
    db.execute(update(SalesDay).where(SalesDay.id=='sales').values(revenue=0,ad_spend=0,units=0));db.commit()
    data=build(db)
    assert data['advertising']['state']=='observed'
    assert data['advertising']['items'][0]['ad_spend']=='0.00'
    assert data['advertising']['items'][0]['drr_state']=='undefined_zero_revenue'
    assert data['advertising']['items'][0]['drr_pct'] is None
    assert data['stock']['items'][0]['coverage_state']=='undefined_zero_sales'
    empty=build_sections(db,'empty','head',START,END,AT,'UTC')
    assert all(section['state']=='no_data' for section in empty.values())
    assert empty['advertising']['counts']['observations']==0


def test_upserted_day_not_double_counted_and_calendar_missing_not_zero(db):
    db.execute(update(SalesDay).where(SalesDay.id=='sales').values(units=7));db.commit()
    data=build(db)
    assert data['advertising']['counts']['observations']==1
    assert data['stock']['items'][0]['observed_days']==1
    assert data['stock']['items'][0]['average_daily_units']=='7.00'
    db.add(SalesDay(tenant_id='a',sku_id='sku',channel='Ozon',account='main',day=date(2030,1,6),units=3,stock=0,revenue=Decimal('10'),ad_spend=Decimal('1'),clicks=0));db.commit()
    assert build(db)['stock']['items'][0]['average_daily_units']=='10.00'


def test_local_business_date_and_half_open_review_window(db):
    # Moscow's yesterday is Jan6 despite start being Jan5 in UTC.
    start=START-timedelta(hours=3);end=END-timedelta(hours=3)
    db.add(Review(tenant_id='a',sku_id='sku',channel='WB',source_id='end',text='boundary',rating=1,safety_flag=False,created_at=end));db.commit()
    data=build_sections(db,'a','head',start,end,AT,'Europe/Moscow')
    assert data['advertising']['counts']['observations']==1
    assert data['advertising']['basis']['first_local_day']=='2030-01-06'
    assert data['reviews']['counts']['registered_in_period']==1


def test_future_sales_and_other_tenant_sources_not_used(db):
    db.add(SalesDay(tenant_id='a',sku_id='sku',channel='WB',account='main',day=date(2030,1,7),units=1000,stock=0,revenue=Decimal('1000'),ad_spend=Decimal('1000'),clicks=0))
    db.add(DataSourceFreshness(tenant_id='b',source_key='sales_history',source_note='PRIVATE',declared_as_of=AT,expected_interval_hours=1));db.commit()
    data=build(db)
    assert data['stock']['items'][0]['average_daily_units']=='3.00'
    assert data['advertising']['source_freshness']['state']=='unavailable'
    db.add(DataSourceFreshness(tenant_id='a',source_key='sales_history',source_note='PRIVATE_NOTE',declared_as_of=AT-timedelta(hours=2),expected_interval_hours=1));db.commit()
    assert build(db)['advertising']['source_freshness']['state']=='stale'


def test_bounded_items_complete_counts_and_row_overflow(db):
    db.add(SalesDay(tenant_id='a',sku_id='sku',channel='Ozon',account='second',day=date(2030,1,6),units=2,stock=0,revenue=Decimal('1'),ad_spend=Decimal('0'),clicks=0));db.commit()
    data=build(db,item_limit=1)
    assert data['advertising']['items_total']==2 and data['advertising']['truncated']
    assert len(data['advertising']['items'])==1
    assert build(db,row_limit=1)['advertising']['missing_reason']=='row_limit_exceeded'
    db.add(SKU(tenant_id='a',code='B',name='B',category='A',price=1,cost=1,stock=1));db.commit()
    assert build(db,row_limit=1)['stock']['missing_reason']=='row_limit_exceeded'


def test_read_time_revoke_financial_and_coverage_permissions(db,monkeypatch):
    data=build(db)
    user={'id':'reader','tenant_id':'a','roles':['head']}
    monkeypatch.setitem(security.PERMISSIONS,'head',{'catalog.read','reviews.read'})
    redacted=redact_sections(data,user,'head')
    assert redacted['advertising']['items']==[] and redacted['prices']['items']==[]
    assert redacted['stock']['items'][0]['average_daily_units'] is None
    assert redacted['stock']['counts']['risk_skus'] is None
    assert data['stock']['items'][0]['average_daily_units']=='3.00'  # original immutable snapshot not edited


@pytest.mark.parametrize('options',[{'item_limit':True},{'item_limit':26},{'row_limit':0},{'row_limit':10001}])
def test_invalid_limits(db,options):
    with pytest.raises(ValueError):build(db,**options)


def test_invalid_window(db):
    with pytest.raises(ValueError):build_sections(db,'a','head',END,START,AT,'UTC')
    with pytest.raises(ValueError):build_sections(db,'a','head',START+timedelta(minutes=1),END,AT,'UTC')


def test_account_and_policy_links_are_tenant_scoped(db):
    db.add(IntegrationAccount(tenant_id='a',system='wb',name='main',secret_ref='TENANT_PRIVATE_SECRET'))
    db.add(ProductPolicy(tenant_id='b',sku_id='sku',price_floor=Decimal('500'),price_ceiling=Decimal('600'),max_drr_pct=Decimal('90'),lead_days=999))
    db.commit()
    data=build(db)
    assert data['advertising']['items'][0]['account_link']=='registered_tenant_account'
    assert data['advertising']['items'][0]['max_drr_pct']=='33.33'
    assert data['prices']['items'][0]['floor']=='11.00'
    assert data['stock']['items'][0]['lead_days']==14
    assert 'SECRET' not in json.dumps(data)


def test_observed_zero_signals_differ_from_absent_reviews(db):
    db.execute(update(Review).where(Review.id=='review').values(rating=5,safety_flag=False));db.commit()
    section=build(db)['reviews']
    assert section['state']=='observed' and section['counts']['negative']==0
    assert section['items_total']==0 and section['items']==[]


def test_missing_price_policy_is_undefined_not_zero_violation(db):
    db.query(ProductPolicy).filter(ProductPolicy.tenant_id=='a').delete();db.commit()
    section=build(db)['prices']
    assert section['state']=='undefined' and section['missing_reason']=='no_price_policies'
    assert section['counts']['without_policy']==1
    assert section['counts']['outside_corridor']==0
