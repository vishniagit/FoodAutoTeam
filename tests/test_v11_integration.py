from datetime import datetime, timezone
from unittest.mock import patch
from sqlalchemy.orm import Session
from apps.api.services.operations import exception_task
from test_api import client, login


def test_exception_task_uses_calendar_and_dedupes_without_deadline_change(client):
    login(client)
    config={'version':0,'timezone':'UTC','workweek':[0,1,2,3,4],'start_minute':540,'end_minute':1020,'overrides':[]}
    assert client.put('/business-calendar',json=config).status_code==200
    instant=datetime(2026,10,9,16,tzinfo=timezone.utc)
    with Session(client.app.state.engine) as db, patch('apps.api.services.operations.now',return_value=instant):
        first=exception_task(db,'demo','test.calendar','object','Test calendar','buyer');db.flush()
        identity=first.id;due=first.due_at;snapshot=first.sla_snapshot
        assert snapshot['basis']=='business_minutes' and snapshot['calendar']['version']==1
        assert due==datetime(2026,10,12,16,tzinfo=timezone.utc)
        db.commit()
    config['version']=1;config['end_minute']=600
    assert client.put('/business-calendar',json=config).status_code==200
    with Session(client.app.state.engine) as db:
        again=exception_task(db,'demo','test.calendar','object','Test calendar','buyer')
        assert again.id==identity and again.sla_snapshot==snapshot
        assert again.due_at.replace(tzinfo=timezone.utc)==due


def test_halfway_presentation_kind_is_optional(client):
    login(client)
    result=client.put('/notification-settings',json={'version':0,'kinds':['task.halfway'],'enabled':True,'timezone':'UTC'})
    assert result.status_code==200,result.text
    assert result.json()['kinds']==['task.halfway']
