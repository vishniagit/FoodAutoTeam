"""Approved service, cash advance and signed correction share one recognition."""
from datetime import date
from decimal import Decimal
from sqlalchemy.orm import Session
from test_api import client
from apps.api.services.business_accrual import projection
from apps.api.services import expense_structure,pnl_sources
from apps.api.pnl_schemas import PnlSettings
from apps.api.opex_models import OpexEntry,CashPolicy
from uuid import uuid4


def amount(engine,month):
    with Session(engine) as db:
        return projection(db,'demo',date(2026,month,1),date(2026,month,28))


def test_closed_structure_keeps_pnl_snapshot_when_live_ledger_changes(client,monkeypatch):
    from test_pnl import get,values,saved,transition
    from apps.api.main import app
    from apps.api.services import pnl
    monkeypatch.setattr(pnl,'today',lambda:date(2026,10,24))
    report=saved(client,values(get(client)))
    response=transition(client,'close',report);assert response.status_code==200,response.text
    user = {'tenant_id': 'demo', 'id': 'demo:head', 'roles': ['head']}

    def structure(first):
        with Session(app.state.engine) as db:
            return expense_structure.report(db, user, date(2026, first, 1), date(2026, 9, 30))

    data = structure(9)
    assert data['frozen'] and data['total']['units'] is None
    assert data['pnl_bridge']['status']=='closed' and data['total']['profit_net']=='300.00'
    combined = structure(8)
    assert combined['closed_months']==['2026-09']
    with Session(app.state.engine) as db:
        db.add(OpexEntry(id=str(uuid4()),tenant_id='demo',day=date(2026,9,15),period=date(2026,9,1),amount=Decimal('9999.00'),
            kind='opex',category_code='rent',category='Synthetic new live cost',created_by='synthetic'))
        db.commit()
    after = structure(9)
    assert after['total']==data['total'] and after['rows']==data['rows'] and after['pnl_bridge']==data['pnl_bridge']
    assert structure(8)['rows']==combined['rows']
