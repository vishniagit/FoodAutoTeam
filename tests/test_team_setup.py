import hashlib
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.models import Task, Audit, now
from apps.api.local_account_models import LocalAccount
from apps.api.workspace_models import Employee
from apps.api.services import local_auth
from apps.api.services.cash_ledger import can_payroll
from scripts.provision_local_admin import provision

PASSWORD = 'synthetic-member-password'


def test_external_login_cannot_impersonate_reserved_local_identity():
    from apps.api.security import claims_actor
    with pytest.raises(HTTPException) as error:
        claims_actor({'sub':'local:synthetic-account','tenant_id':'demo','realm_access':{'roles':['admin']}})
    assert error.value.status_code==403


def owner(client):
    with Session(app.state.engine) as db:
        data = provision(db, login='administrator', tenant='demo', hours=24, payroll=True); db.commit()
        token = local_auth.setup(db, data['token'], PASSWORD)
    client.cookies.set('slim_session', token)
    return token


def token_of(link): return parse_qs(urlsplit(link['setup_path']).fragment)['setup'][0]


def task(role='buyer', tenant='demo', assignee_id=None):
    with Session(app.state.engine) as db:
        row = Task(tenant_id=tenant, title='Synthetic queued work', role=role, source='manual',
            status='open', priority='normal', due_at=now()+timedelta(days=1), assignee_id=assignee_id)
        db.add(row); db.commit(); return row.id
