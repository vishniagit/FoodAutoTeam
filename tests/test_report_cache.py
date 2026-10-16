"""Heavy reports are computed once while their data stands; one request shares overviews across roles."""
from datetime import timedelta
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_api import client,login
from test_stock_signals_v2 import seed
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceJob as Job
from apps.api.services import trends_v2, stock_v2


def counting(monkeypatch,module,name):
    calls=[];original=getattr(module,name)
    def wrapped(*a,**k):calls.append(1);return original(*a,**k)
    monkeypatch.setattr(module,name,wrapped);return calls


def test_report_is_computed_again_only_when_data_changes(client,monkeypatch):
    seed([('W1','Москва','POPULAR',10)],[('ozon',d,1,{}) for d in range(3,40)])
    calls=counting(monkeypatch,trends_v2,'report')
    login(client)
    first=client.get('/v2/sales/trends').json();second=client.get('/v2/sales/trends').json()
    assert len(calls)==1 and first==second
    # Another set of permissions has its own entry.
    login(client,'viewer');client.get('/v2/sales/trends');assert len(calls)==2
    # A finished marketplace load: computed again.
    with Session(app.state.engine) as db:
        db.execute(update(Job).values(updated_at=now()+timedelta(seconds=1)));db.commit()
    login(client);client.get('/v2/sales/trends');assert len(calls)==3


def test_cached_report_is_a_copy(client):
    from apps.api.services.report_cache import cached
    with Session(app.state.engine) as db:
        user={'tenant_id':'demo','roles':['head'],'id':'x'}
        a=cached(db,user,'t',lambda:{'items':[1]});a['items'].append(2)
        assert cached(db,user,'t',lambda:{'items':[9]})=={'items':[1]}


def test_digest_for_every_role_reads_stock_once(client,monkeypatch):
    from apps.api.security import ROLES
    from apps.api.services import morning_v2
    seed([('W1','Москва','POPULAR',10)],[('ozon',d,1,{}) for d in range(1,20)])
    calls=counting(monkeypatch,stock_v2,'seller_schemas')
    with Session(app.state.engine) as db:
        morning_v2.overview(db,{'tenant_id':'demo','roles':['head'],'id':'x'},list(ROLES))
    assert len(calls)==1
