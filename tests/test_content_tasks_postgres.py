"""Competing content corrections serialize even before catalog mapping."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from test_postgres import postgres

from apps.api.models import Task, now
from apps.api.marketplace_work_models import MarketplaceAccount as Account
from apps.api.services import content_v2


@pytest.mark.parametrize('legacy',[False,True])
def test_competing_unmapped_content_tasks_reuse_one_identity(postgres,monkeypatch,legacy):
    user={'id':'synthetic-designer','tenant_id':'one','roles':['designer']}
    with Session(postgres) as db:
        account=Account(tenant_id='one',provider='wb',account_key='content-review',label='Synthetic account',secret_ref='synthetic')
        db.add(account);db.flush();account_id=account.id
        if legacy:
            db.add(Task(tenant_id='one',title='Legacy correction',role='designer',source='v2.content',object_ref='wb:123',due_at=now()))
        db.commit()
    monkeypatch.setattr(content_v2,'latest_cards',lambda *_:{(account_id,'123'):({'nmID':123,'title':'Unmapped synthetic card','photos':[]},now())})
    monkeypatch.setattr(content_v2,'ozon_cards',lambda *_:{})
    reference='wb:'+account_id+':123'

    def correct(_):
        with Session(postgres) as db:
            db.execute(text("SET LOCAL statement_timeout='15s'"))
            task=content_v2.content_task(db,user,reference,'designer','Synthetic correction')
            db.commit()
            return task.id

    with ThreadPoolExecutor(max_workers=2) as pool:
        identities=list(pool.map(correct,range(2)))
    assert len(set(identities))==1
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(Task).where(Task.tenant_id=='one',Task.source=='v2.content'))==1
        assert db.get(Task,identities[0]).object_ref==reference
