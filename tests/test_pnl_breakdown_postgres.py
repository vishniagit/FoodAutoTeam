"""One native financial snapshot despite a provider/journal writer committing."""
from contextlib import nullcontext
from datetime import date
from decimal import Decimal
import pytest
from sqlalchemy import select,text
from sqlalchemy.orm import Session
from test_postgres import postgres
from apps.api.opex_models import OpexEntry
from apps.api.services import pnl_breakdown,pnl,cash_ledger

USER={'tenant_id':'drilldown-native','id':'synthetic-native-reader','roles':['finance'],'demo':False}


@pytest.mark.parametrize('connection_bound',[False,True])
def test_native_breakdown_uses_one_read_only_snapshot(postgres,monkeypatch,connection_bound):
    with Session(postgres) as db:
        cash_ledger.seed(db,USER['tenant_id'])
        row=OpexEntry(tenant_id=USER['tenant_id'],day=date(2020,9,2),period=date(2020,9,1),amount=100,
            kind='opex',category_code='rent',category='Аренда',source={},created_by='synthetic')
        db.add(row);db.commit();identity=row.id
    original=pnl.report;observed=[]
    def paused(reader,user,month,**kwargs):
        assert reader.scalar(text('SHOW transaction_read_only'))=='on'
        assert reader.scalar(text('SHOW transaction_isolation'))=='repeatable read'
        # Reading the row pins this transaction before the independent writer.
        observed.append(reader.scalar(select(OpexEntry.amount).where(OpexEntry.id==identity)))
        with Session(postgres) as writer:
            writer.get(OpexEntry,identity).amount=200;writer.commit()
        return original(reader,user,month,**kwargs)
    monkeypatch.setattr(pnl,'report',paused)
    with postgres.connect() if connection_bound else nullcontext(postgres) as bind:
        with Session(bind=bind) as db:
            result=pnl_breakdown.breakdown(db,USER,'2020-09','company_opex')
    assert observed==[Decimal('100.00')]
    assert result['automatic_amount']=='100.00'
    assert result['categories'][0]['amount']=='100.00'
    assert result['reconciliation']['remainder']=='0.00'
    with Session(postgres) as db:assert db.get(OpexEntry,identity).amount==200
