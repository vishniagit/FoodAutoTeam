import sqlite3
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.domains import forecast_decisions
from apps.api.models import SKU,now
from apps.api.workspace_models import SalesDay
from test_api import client,login


def test_saved_seasonal_forecast_serializes_independent_source_writer(client,monkeypatch):
    login(client)
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'))
        identity=sku.id
        for offset in range(1,57):
            db.add(SalesDay(tenant_id='demo',sku_id=identity,channel='WB',account='manual',day=now().date()-timedelta(days=offset),units=3,stock=1,revenue=0))
        db.commit()
    original=forecast_decisions.preview
    attempts=[]
    def interleaved(*args,**kwargs):
        import pytest
        with sqlite3.connect(app.state.engine.url.database,timeout=0) as connection:
            with pytest.raises(sqlite3.OperationalError,match='locked'):
                connection.execute("UPDATE sales_days SET units=999 WHERE tenant_id='demo' AND sku_id=?",(identity,))
            attempts.append(True)
        return original(*args,**kwargs)
    monkeypatch.setattr(forecast_decisions,'preview',interleaved)
    response=client.post('/forecast-decisions',json={'sku_id':identity,'title':'Serialized seasonal snapshot','forecast_mode':'seasonal','lead_days':7,'moq':1,'pack_size':1})
    assert response.status_code==201,response.text
    row=response.json()
    assert attempts==[True] and row['result_snapshot']['forecast']['daily']=='3.000000'
    with sqlite3.connect(app.state.engine.url.database,timeout=0) as connection:
        connection.execute("UPDATE sales_days SET units=999 WHERE tenant_id='demo' AND sku_id=?",(identity,))
    assert client.get(f"/forecast-decisions/{row['id']}/replay").json()['matches']
