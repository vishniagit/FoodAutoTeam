"""Stock turnover on marketplace warehouses: bands of days of cover and money in stock."""
from test_api import client,login
from test_stock_signals_v2 import seed
from test_stock_wb_fbs_v2 import wb_stock,OWN
from apps.api.services.turnover_v2 import band


def test_bands_by_days_of_cover():
    assert [band(d) for d in (0,30,31,60,61,120,121,None)]==['fast','fast','normal','normal','slow','slow','stuck','stuck']


def test_turnover_by_marketplace_with_money(client):
    # Ozon: 90 in stock, 1 a day from Ozon warehouses at 1000 ₽ → 90 days, slow.
    # WB: 40 in stock, sold only from the seller's warehouse → stuck.
    sku=seed([('W1','Москва','POPULAR',90)],[('ozon',d,1,{}) for d in range(1,29)]+[('wb',d,1,OWN) for d in range(1,29)]);wb_stock(40)
    login(client);d=client.get('/v2/supply/turnover').json()
    items={i['provider']:i for i in d['items'] if i['id']==sku}
    assert items['ozon']['band']=='slow' and items['ozon']['days']==90 and items['ozon']['price']=='1000' and items['ozon']['value']=='90000'
    assert items['wb']['band']=='stuck' and items['wb']['days'] is None and items['wb']['value']=='40000'
    bands={b['band']:b for b in d['bands']}
    assert bands['slow']['channels']['ozon']=={'units':90,'products':1,'value':'90000'} and bands['stuck']['channels']['wb']['units']==40
    assert d['units']==130 and d['value']=='130000' and d['value_known']
    # Stuck first.
    assert d['items'][0]['band']=='stuck'
