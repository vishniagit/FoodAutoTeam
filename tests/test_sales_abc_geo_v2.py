"""ABC groups of products by revenue and the WB geography of buyers."""
from datetime import timedelta
from decimal import Decimal
from test_api import client,login
from test_money_v2 import seed
from apps.api.services.abc_v2 import classify
from apps.api.services.marketplace_reports import today as moscow_today


def test_classify_leader_is_always_a_and_zero_revenue_is_c():
    out=classify({'x':Decimal(90),'y':Decimal(6),'z':Decimal(4),'n':Decimal(0),'r':Decimal(-5)})
    assert [out[k][0] for k in 'xyznr']==['A','B','C','C','C']
    assert out['x'][1]==90 and out['y'][2]==96
    assert classify({'only':Decimal(1)})['only'][0]=='A' and classify({})=={}


def test_abc_groups_previous_class_and_gone_products(client):
    end=moscow_today()-timedelta(days=1);since=end-timedelta(days=29);before=since-timedelta(days=5)
    sku=seed([('wb','sales','123',end,'sale',Decimal(8000),8,{}),('ozon','sales','999',end,'sale',Decimal(1500),3,{}),('wb','sales','555',end,'sale',Decimal(500),1,{}),
              ('ozon','sales','999',before,'sale',Decimal(9000),9,{}),('wb','sales','777',before,'sale',Decimal(1000),1,{})],since-timedelta(days=40),end)
    login(client);r=client.get('/v2/sales/abc?days=30');assert r.status_code==200,r.text
    d=r.json();items={i['code'] if not i['id'] else i['id']:i for i in d['items']}
    assert Decimal(d['total'])==10000 and d['complete'] and d['stock_known']
    assert items[sku]['grade']=='A' and items[sku]['share']=='80.0' and items[sku]['previous_grade'] is None
    assert items['999']['grade']=='B' and items['999']['previous_grade']=='A' and items['999']['cumulative']=='95.0'
    assert items['555']['grade']=='C'
    assert [(g['grade'],g['products']) for g in d['groups']]==[('A',1),('B',1),('C',1)] and d['groups'][0]['share']=='80.0'
    assert [(g['code'],g['grade']) for g in d['gone']]==[('777','B')]
    assert client.get('/v2/sales/abc?days=3').status_code==422
    login(client,'buyer');assert client.get('/v2/sales/abc').status_code==403


def test_geo_by_district_region_country_and_warehouse(client):
    end=moscow_today()-timedelta(days=1);since=end-timedelta(days=29);before=since-timedelta(days=3)
    msk={'countryName':'Россия','oblastOkrugName':'Центральный федеральный округ','regionName':'Москва','warehouseType':'Склад продавца'}
    spb={'countryName':'Россия','oblastOkrugName':'Северо-Западный федеральный округ','regionName':'Санкт-Петербург','warehouseType':'Склад WB'}
    kz={'countryName':'Казахстан','oblastOkrugName':'','regionName':'Алматы','warehouseType':'Склад продавца'}
    sku=seed([('wb','sales','123',end,'sale',Decimal(3000),3,msk),('wb','sales','123',end,'return',Decimal(-1000),-1,msk),('wb','sales','456',end,'sale',Decimal(1000),1,spb),
              ('wb','sales','456',end,'sale',Decimal(1000),1,kz),('wb','sales','123',before,'sale',Decimal(2000),2,msk),('ozon','sales','999',end,'sale',Decimal(700),7,{})],since-timedelta(days=40),end)
    login(client);r=client.get('/v2/sales/geo?days=30');assert r.status_code==200,r.text
    d=r.json()
    assert d['connected'] and d['complete'] and d['units']==5 and d['returns']==1 and Decimal(d['revenue'])==4000 and d['previous_units']==2
    assert d['abroad']==1 and d['shipped']=={'seller':4,'wb':1,'other':0} and d['region_count']==3
    assert [(o['short'],o['units'],o['previous_units']) for o in d['okrugs']]==[('Центральный',3,2),('Северо-Западный',1,0)]
    assert d['regions'][0]=={'name':'Москва','area':'Центральный','units':3,'returns':1,'revenue':'2000.00','previous_units':2,'share':60.0}
    assert next(r for r in d['regions'] if r['name']=='Алматы')['area']=='Казахстан'
    assert [c['name'] for c in d['countries']]==['Россия','Казахстан']
    one=client.get(f'/v2/sales/geo?days=30&sku={sku}').json()
    assert one['product']['id']==sku and one['units']==3 and [r['name'] for r in one['regions']]==['Москва']
    assert client.get('/v2/sales/geo?sku=nope').status_code==404


def test_xyz_variation_bounds():
    from apps.api.services.abc_v2 import variation,xyz
    assert variation([5]*8)==0 and xyz(variation([5]*8))=='X'
    assert xyz(variation([3,7]*4))=='Y' and xyz(variation([4,6]*4))=='X' and xyz(variation([10,0]*4))=='Z'
    assert variation([0]*8) is None and xyz(None) is None


def test_abc_marks_steady_irregular_and_new_demand(client):
    end=moscow_today()-timedelta(days=1);start=end-timedelta(days=55)
    rows=[('wb','sales','123',start+timedelta(days=d),'sale',Decimal(100),1,{}) for d in range(56)]
    rows+=[('ozon','sales','999',start,'sale',Decimal(700),7,{}),('ozon','sales','999',end,'sale',Decimal(700),7,{}),('wb','sales','555',end,'sale',Decimal(50),1,{})]
    sku=seed(rows,start-timedelta(days=60),end)
    login(client);d=client.get('/v2/sales/abc?days=30').json()
    items={i['id'] or i['code']:i for i in d['items']}
    assert d['weeks']==8 and (items[sku]['xyz'],items[sku]['variation'])==('X',0)
    assert items['999']['xyz']=='Z' and items['555']['xyz'] is None and items['555']['variation'] is None
    assert d['matrix']['AX']==1 and sum(d['matrix'].values())==2
