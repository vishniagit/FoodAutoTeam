"""SQL paging and filters must preserve the core WB operation interpretation."""
from decimal import Decimal
import socket
import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session
from test_wb_finance_v2 import client, source, request, settlement, DAY
from apps.api.main import app
from apps.api.services import wb_finance_v2 as service
from apps.api.services.wb_finance_math import GROUPS

@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args,**kwargs):raise AssertionError('WB fixtures never call the marketplace')
    monkeypatch.setattr(socket.socket,'connect',forbidden)
    monkeypatch.setattr(socket,'create_connection',forbidden)


def test_sql_filters_and_pagination_match_core_rows(client):
    source(settlement())
    request(client)
    with Session(app.state.engine) as db:
        _,rows=service.report_data(db,{'id':'fixture','tenant_id':'demo','roles':['head'],'demo':True},DAY,DAY,operations=True)
    statements=[]
    def capture(conn,cursor,statement,parameters,context,executemany):statements.append(statement)
    event.listen(app.state.engine,'before_cursor_execute',capture)
    try:
        for category in GROUPS:
            expected=[r['key'] for r in rows if Decimal(r['components'].get(category,'0'))]
            result=request(client,'/v3/finance/advanced/wb/operations',category=category,limit=1).json()
            assert result['total']==len(expected),category
            assert [r['key'] for r in result['items']]==expected[:1],category
            if len(expected)>1:
                next_page=request(client,'/v3/finance/advanced/wb/operations',category=category,offset=1,limit=1).json()
                assert [r['key'] for r in next_page['items']]==expected[1:2]
        for query in ['Общая операция','Программа лояльности','101','Возврат']:
            expected=[r['key'] for r in rows if query.casefold() in ' '.join(str(r.get(k) or '') for k in ('id','report_id','name','code','operation','external_sku')).casefold()]
            result=request(client,'/v3/finance/advanced/wb/operations',q=query).json()
            assert [r['key'] for r in result['items']]==expected,query
        assert any('marketplace_facts' in query and 'LIMIT' in query and 'LEFT OUTER JOIN' in query for query in statements)
    finally:event.remove(app.state.engine,'before_cursor_execute',capture)


def test_expected_payout_uses_same_math_including_loyalty_and_transport_reference(client):
    from apps.api.services.payouts_v2 import overview
    from apps.api.services.wb_finance_math import split
    from test_wb_finance_v2 import row
    raws=settlement()+[row(13,docTypeName=None,sellerOperName=None,forPay='2.01',quantity=0)]
    source(raws)
    with Session(app.state.engine) as db:
        result=overview(db,{'id':'fixture','tenant_id':'demo','roles':['head'],'demo':True})
    expected=sum((split(raw)['payout'] for raw in raws),Decimal(0))
    assert sum((Decimal(r['amount']) for r in result['items']),Decimal(0))==expected
