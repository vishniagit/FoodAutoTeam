"""Stock turnover on marketplace warehouses: bands of days of cover and money in stock."""
from test_api import client,login
from test_stock_signals_v2 import seed
from apps.api.services.turnover_v2 import band


def test_bands_by_days_of_cover():
    assert [band(d) for d in (0,30,31,60,61,120,121,None)]==['fast','fast','normal','normal','slow','slow','stuck','stuck']
