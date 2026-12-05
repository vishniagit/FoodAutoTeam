"""Regressions behind the supply screens: split stock, source freshness and zero lead time."""
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from uuid import uuid4
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace import sku
from apps.api.main import app
from apps.api.models import SKU
from apps.api.workspace_models import Supplier
from apps.api.domains.workspace_v2 import supply_line


def product(channels):
    return {'id':'p','code':'P','name':'Товар','version':1,'unit_factor_confirmed':True,'channels':channels}


def channel(stock,units=30):return {'stock':stock,'units':units,'sales_complete':True}


def configured_basis(pack=1):
    supplier=SimpleNamespace(id='s',name='Поставщик',version=1,lead_days=10,moq=1,pack_size=1)
    condition=SimpleNamespace(supplier_id='s',sku_version=1,supplier_version=1,lead_days=0,moq=1,pack_units=pack)
    return ({'p':condition},{'s':supplier},21,0)


def test_surplus_covers_purchase_demand_and_preserves_a_shipment_signal():
    row=supply_line(product({'wb':channel(1000),'ozon':channel(0)}),configured_basis())
    assert row['enough'] and row['quantity']==0 and row['days_stock']=='500.0'
    shortage, = row['shipment_shortages']
    assert shortage['provider']=='ozon' and shortage['days']=='0.0'
    row=supply_line(product({'wb':channel(1000),'ozon':channel(30)}),configured_basis())
    assert row['enough'] and row['quantity']==0 and not row['shipment_shortages']


def test_explicit_zero_supplier_lead_time_is_preserved():
    row=supply_line(product({'wb':channel(0)}),configured_basis())
    assert row['lead_days']==0 and row['quantity']==21


def test_s1_lead_time_informs_planning_without_confirming_supplier_terms():
    conditions, suppliers, target, _ = configured_basis()
    conditions['p'].lead_days = None
    row = supply_line(product({'wb': channel(10)}), (conditions, suppliers, target, 14))
    assert row['lead_days'] == 14 and row['days_stock'] == '10.0'
    assert row['missing_parameters'] == ['lead_days'] and row['quantity'] is None


def test_missing_parameters_keep_stock_visible_without_a_purchase_estimate():
    row=supply_line(product({'wb':channel(1000),'ozon':channel(0)}),({},{},21,0))
    assert row['quantity'] is None and row['estimate_quantity'] is None
    assert row['stock']==1000 and row['days_stock']=='500.0' and row['enough'] is False
    assert row['parameters_complete'] is False
    assert set(row['missing_parameters'])=={'supplier','lead_days','moq','pack_units'}
    assert row['reason']=='Сверьте актуального поставщика и параметры закупки'


def test_unknown_pair_pack_does_not_use_the_supplier_hint():
    row=supply_line(product({'wb':channel(0)}),configured_basis(pack=None))
    assert row['quantity'] is None and row['estimate_quantity'] is None
    assert row['missing_parameters']==['pack_units'] and row['pack_size'] is None
