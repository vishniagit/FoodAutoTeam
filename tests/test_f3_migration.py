"""F3 migration roundtrip on disposable databases; no application DB URL."""
import os
from pathlib import Path
from datetime import datetime, timezone
import pytest
from sqlalchemy import create_engine, inspect, text, MetaData, Table
from alembic import command
from alembic.config import Config


@pytest.fixture(params=['sqlite','postgresql'])
def migration_engine(request,tmp_path):
    if request.param=='sqlite':
        engine=create_engine('sqlite:///'+str(tmp_path/'f3-migration.db'))
    else:
        url=os.getenv('F3_TEST_DATABASE_URL')
        owned=os.getenv('F3_TEST_CLUSTER_DIR')
        if not url or not owned:pytest.skip('F3-owned PostgreSQL not configured')
        assert Path(owned).resolve()==Path('/tmp/codex-F3-postgres/data')
        engine=create_engine(url)
        with engine.connect() as conn:
            assert Path(conn.scalar(text('SHOW data_directory'))).resolve()==Path(owned).resolve()
    yield engine
    engine.dispose()


def config(connection):
    value=Config('alembic.ini');value.attributes['connection']=connection
    return value


def test_f3_upgrade_downgrade_check_and_personal_backfill(migration_engine):
    with migration_engine.begin() as conn:
        cfg=config(conn)
        command.upgrade(cfg,'head')
        command.check(cfg)

        command.downgrade(cfg,'f3c4d5e6a7b8')
        assert 'subject' not in {c['name'] for c in inspect(conn).get_columns('notifications')}
        command.upgrade(cfg,'head')
        command.check(cfg)
        command.downgrade(cfg,'f3c4d5e6a7b8')
        metadata=MetaData()
        approvals=Table('approvals',metadata,autoload_with=conn)
        notices=Table('notifications',metadata,autoload_with=conn)
        instant=datetime.now(timezone.utc)
        conn.execute(approvals.insert().values(id='legacy-approval',tenant_id='f3-migration',title='Согласование',description='',requester='author',requester_roles=['head'],template_id='legacy-template',route=['head'],mode='sequential',current_step=1,status='approved',version=2,object_type='proposal',snapshot={},created_at=instant,updated_at=instant))
        conn.execute(notices.insert().values(id='legacy-result',tenant_id='f3-migration',kind='approval.result',object_ref='legacy-approval',role='head',title='Решение',event_count=1,last_event_at=instant,created_at=instant,updated_at=instant))
        command.upgrade(cfg,'head')
        assert conn.scalar(text("SELECT subject FROM notifications WHERE id='legacy-result'"))=='author'
        with pytest.raises(RuntimeError,match='personal notifications'):
            with conn.begin_nested():
                command.downgrade(cfg,'f3c4d5e6a7b8')
        command.check(cfg)




def test_postgres_worker_skips_a_row_locked_by_cancellation(migration_engine):
    if migration_engine.dialect.name!='postgresql':pytest.skip('Row-lock regression needs PostgreSQL')
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from apps.api.mp_action_models import MPAction, MPActionLane
    from apps.api.services import mp_action_worker
    from apps.api.models import now
    with Session(migration_engine) as db:
        db.add(MPActionLane(provider='wb',catalog_cursor={}))
        db.add(MPAction(id='locked-cancel',tenant_id='f3-lock',provider='wb',kind='question_answer',subject='test',
            payload={},preview={},request={},response={},status='confirmed',version=1,created_by='author',confirmed_at=now()))
        db.commit()
    with Session(migration_engine) as cancelling,Session(migration_engine) as worker:
        row=cancelling.scalar(select(MPAction).where(MPAction.id=='locked-cancel').with_for_update())
        row.status='cancelled';row.version+=1;cancelling.flush()
        assert mp_action_worker.step(worker,'wb',executor_factory=lambda *args:pytest.fail('Cancelled row reached transport')) is None
        cancelling.commit()
    with Session(migration_engine) as db:assert db.get(MPAction,'locked-cancel').status=='cancelled'
