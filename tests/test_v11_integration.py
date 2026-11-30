from datetime import datetime, timezone
from unittest.mock import patch
from sqlalchemy.orm import Session
from apps.api.services.operations import exception_task
from test_api import client, login


def test_halfway_presentation_kind_is_optional(client):
    login(client)
    result=client.put('/v3/settings/notifications',json={'version':0,'kinds':['task.halfway'],'enabled':True,'timezone':'UTC'})
    assert result.status_code==200,result.text
    assert result.json()['kinds']==['task.halfway']
