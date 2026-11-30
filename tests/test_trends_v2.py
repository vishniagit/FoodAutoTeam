"""Products growing, falling, new or no longer selling, with stock on the marketplace warehouses."""
from datetime import timedelta
from test_api import client,login
from test_stock_signals_v2 import seed
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.services.trends_v2 import status

money=lambda value:{'amount':str(value),'currency':'RUB'}
OZON={'posting':{'products':[{'sku':456,'quantity':1,'commission':{'sale_amount':money(1000)}}]}}
WB={'priceWithDisc':1000}


def ago(week,units,raw,provider):
    """Sales in one of the 8 full weeks (0 is the oldest), as days ago for the seed."""
    today=moscow_today();until=today-timedelta(days=1)
    last=until-timedelta(days=(until.weekday()+1)%7);start=last-timedelta(days=55)
    day=start+timedelta(days=7*week+2)
    return [(provider,(today-day).days,1,raw)]*units


def test_status_of_weekly_units():
    assert status([3,3,3,3,6,6,6,6])=='up' and status([6,6,6,6,3,3,3,3])=='down' and status([5,5,5,5,5,5,6,5])=='steady'
    assert status([0,0,0,0,2,2,2,2])=='new' and status([3,3,3,3,1,1,0,0])=='stopped' and status([1,1,1,1,1,1,1,1])=='few'
