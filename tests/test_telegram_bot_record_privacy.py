"""The finance registry cannot bypass Telegram management access controls."""
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from test_api import client, login
from apps.api.main import app
from apps.api.models import SKU
from apps.api.calculation_models import CalculationRecord
from apps.api.services.telegram_report_settings import digest


@pytest.mark.parametrize('kind',[
    'telegram_bot_link','telegram_bot_binding','telegram_bot_draft',
    'telegram_bot_update','telegram_bot_poll','telegram_bot_offset',
])
def test_bot_state_is_hidden_from_calculation_history_and_export(client,kind):
    login(client)
    marker='private-bot-state-'+str(uuid4())
    with Session(app.state.engine) as db:
        sku=SKU(tenant_id='demo',code='PRIVACY-'+str(uuid4()),name='Synthetic',category='Test',
            stock=0,cost=0,price=0,status='active')
        db.add(sku);db.flush()
        value={'private':marker}
        row=CalculationRecord(tenant_id='demo',sku_id=sku.id,kind=kind,request_key=str(uuid4()),
            request_hash=digest(value),fingerprint=digest(value),snapshot=value,created_by='synthetic')
        db.add(row);db.commit()
        identity,sku_id=row.id,sku.id
    history=client.get('/calculation-center/products/'+sku_id+'/records')
    assert history.status_code==200 and history.json()['items']==[]
    export=client.get('/calculation-center/records/'+identity+'/export')
    assert export.status_code==404 and marker not in export.text
