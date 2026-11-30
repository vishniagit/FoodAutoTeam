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


def test_xyz_variation_bounds():
    from apps.api.services.abc_v2 import variation,xyz
    assert variation([5]*8)==0 and xyz(variation([5]*8))=='X'
    assert xyz(variation([3,7]*4))=='Y' and xyz(variation([4,6]*4))=='X' and xyz(variation([10,0]*4))=='Z'
    assert variation([0]*8) is None and xyz(None) is None
