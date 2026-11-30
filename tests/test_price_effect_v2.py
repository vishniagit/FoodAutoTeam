"""Price and sales by week, price changes against the marketplace, and WB delivery time in the funnel."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import sources
from test_stuck_funnel_v2 import job,card
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceOffer as Offer,MarketplaceFact as Fact
from apps.api.services.assortment import import_assortment
from apps.api.services.price_effect_v2 import changes,relative,WEEKS
from apps.api.services.funnel_v2 import causes


def weeks(prices,units=None):
    units=units or [7]*len(prices)
    return [[u,Decimal(p)*u if p else Decimal(0),Decimal(0)] for p,u in zip(prices,units)]


def test_a_price_step_that_held_is_a_change():
    found=changes(weeks([100,100,100,110,120,120,120],[7,7,7,7,14,14,14]))
    assert len(found)==1
    c=found[0]
    assert c['week']==3 and c['before']==100 and c['after']==120 and not c['pending']
    assert c['units_before']==7 and c['units_after']==14 and c['revenue_before']==700 and c['revenue_after']==1680


def test_a_one_week_promotion_is_not_a_change():
    assert changes(weeks([100,100,80,100,100]))==[]


def test_a_change_in_the_last_week_is_too_early():
    found=changes(weeks([100,100,100,120]))
    assert len(found)==1 and found[0]['pending'] and found[0]['units_after'] is None


def test_against_the_marketplace():
    assert relative(10,-10)==22.2 and relative(-20,-20)==0 and relative(None,5) is None
