from datetime import timedelta
from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.services.price_effect_conclusions import conclusion
from test_api import client, login
from test_stock_signals_v2 import seed
from test_trends_v2 import WB, OZON


def test_price_conclusions_separate_demand_revenue_and_buyer_exposure():
    move={'price_change':20,'buyer_change':20,'units_change':-20,'revenue_change':10}
    result=conclusion(move,2,2,True)
    assert result['demand']=='down' and result['revenue']=='up' and result['confidence']=='observed'
    assert 'меньшем количестве' in result['text']
    hidden=conclusion({**move,'buyer_change':0.5},2,2,True)
    assert hidden['confidence']=='preliminary' and 'почти не изменилась' in hidden['text']
    early=conclusion({**move,'units_change':None,'revenue_change':None},2,0,True)
    assert early['confidence']=='insufficient' and early['demand']=='unknown'
    partial=conclusion(move,2,1,False)
    assert partial['confidence']=='preliminary' and 'не полностью' in partial['text']
    lower=conclusion({'price_change':-20,'buyer_change':-20,'units_change':10,'revenue_change':-15},2,2,True)
    assert 'не компенсировал' in lower['text']
    flat=conclusion({**move,'units_change':2,'revenue_change':-1},2,2,True)
    assert flat['demand']==flat['revenue']=='flat'
