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


def test_cached_report_is_a_copy(client):
    from apps.api.services.report_cache import cached
    with Session(app.state.engine) as db:
        user={'tenant_id':'demo','roles':['head'],'id':'x'}
        a=cached(db,user,'t',lambda:{'items':[1]});a['items'].append(2)
        assert cached(db,user,'t',lambda:{'items':[9]})=={'items':[1]}
