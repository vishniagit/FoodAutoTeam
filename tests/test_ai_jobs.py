"""Queued AI drafts: settings, rights, tenant isolation, validation and decisions."""
import asyncio
import json
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from apps.api.main import app
from apps.api.models import SKU
from apps.api.ai_job_models import AIJob
from apps.api.connectors import codex_cli
from apps.api.services import ai_jobs
from apps.api.services.ai_codex import CodexProvider
from test_api import client, login

GOOD = {'title': 'Гранола с миндалём, хрустящий завтрак', 'description': 'Хрустящая гранола с миндалём для завтрака. ' * 4,
        'highlights': ['Хрустящая', 'С миндалём', 'Для завтрака'], 'missing': ['Состав', 'Масса нетто']}


@pytest.fixture
def codex(monkeypatch):
    state = {'reply': GOOD, 'prompts': []}
    monkeypatch.setattr(codex_cli, 'binary', lambda: '/bin/true')
    async def complete(prompt, *, timeout=150.0, model=None):
        state['prompts'].append(prompt)
        return json.dumps(state['reply'], ensure_ascii=False), {'input_tokens': 10, 'output_tokens': 5}
    monkeypatch.setattr(codex_cli, 'complete', complete)
    return state


def sku_id(code='ST-001'):
    with Session(app.state.engine) as db: return db.scalar(select(SKU.id).where(SKU.tenant_id == 'demo', SKU.code == code))


def drain():
    sessions = sessionmaker(bind=app.state.engine)
    while True:
        with sessions() as db: job = ai_jobs.claim(db)
        if job is None: return
        asyncio.run(ai_jobs.run(sessions, {'codex': CodexProvider()}, job))


def test_runner_takes_codex_research_one_at_a_time(client, monkeypatch):
    from apps.worker import ai_jobs as runner
    from apps.api.services import discovery
    seen = []
    monkeypatch.setattr(discovery, 'provider_kind', lambda: 'codex')
    monkeypatch.setattr(discovery, 'tick', lambda engine: seen.append(engine) or {'processed': 0})
    sessions = sessionmaker(bind=app.state.engine)
    async def main():
        stop = asyncio.Event()
        async def later(): await asyncio.sleep(0.05); stop.set()
        await asyncio.gather(runner.loop(sessions, {}, idle=0.01, stop=stop, research_every=10), later())
    asyncio.run(main())
    assert seen == [app.state.engine]  # once per interval, in a thread, with the runner's engine


def test_paused_images_neither_enqueue_nor_launch(client, monkeypatch, tmp_path):
    from fastapi import HTTPException
    from apps.api.services import ai_global, card_images, codex_runner

    monkeypatch.setenv('PACKAGING_CODEX_DIR', str(tmp_path / 'design'))
    monkeypatch.setattr(codex_runner, 'enabled', lambda: True)
    monkeypatch.setattr(codex_runner, 'generate', lambda *args: pytest.fail('A paused image must never generate'))
    sessions = sessionmaker(bind=app.state.engine)
    actor = {'id': 'admin', 'tenant_id': 'demo', 'roles': ['admin']}
    with sessions() as db:
        job = AIJob(tenant_id='demo', task_code='card_images', subject_type='design_revision', subject_id='revision',
                    requested_by='admin', roles=['admin'], idempotency_key='paused-image', status='running')
        db.add(job)
        ai_global.set_enabled(db, actor, False, 0)
        db.commit()
        identity = job.id
        with pytest.raises(HTTPException, match='ИИ выключен') as error:
            ai_jobs.enqueue(db, actor, 'card_images', 'revision', 'new-paused-image')
        assert error.value.status_code == 409
    card_images.run_sync(sessions, identity)
    with sessions() as db:
        job = db.get(AIJob, identity)
        assert job.status == 'failed' and job.error == ai_global.OFF


def test_ai_global_migration_rolls_back_active_pause(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect
    from apps.api.ai_models import AIRouteConfig
    from apps.api.services.ai_global import set_enabled

    engine = create_engine(f'sqlite:///{tmp_path / "ai-migration.db"}')
    config = Config('alembic.ini')
    parent, revision = 'au1a1b2c3d4e', 'aig1a1b2c3d4'
    with engine.begin() as conn:
        config.attributes['connection'] = conn
        command.upgrade(config, parent)
        assert 'ai_global_settings' not in inspect(conn).get_table_names()
        command.upgrade(config, revision)
        assert 'ai_global_settings' in inspect(conn).get_table_names()
    with Session(engine) as db:
        active = AIRouteConfig(tenant_id='migration', task_code='day_summary', data_class='internal', enabled=True)
        off = AIRouteConfig(tenant_id='migration', task_code='block_explain', data_class='internal', enabled=False)
        db.add_all([active, off])
        db.commit()
        set_enabled(db, {'tenant_id': 'migration', 'id': 'admin'}, False, 0)
        db.commit()
    with engine.begin() as conn:
        config.attributes['connection'] = conn
        command.downgrade(config, parent)
        assert 'ai_global_settings' not in inspect(conn).get_table_names()
    with Session(engine) as db:
        states = dict(db.execute(select(AIRouteConfig.task_code, AIRouteConfig.enabled)
                                 .where(AIRouteConfig.tenant_id == 'migration')).all())
        assert states == {'day_summary': True, 'block_explain': False}
    engine.dispose()


def test_ai_settings_domain_imports_first_in_a_fresh_process():
    """A test or tool importing the AI settings domain first must not hit the
    cycle through services.ai_jobs -> card_images -> platform_editor -> platform_v3."""
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run([sys.executable, "-c", "import apps.api.domains.ai_jobs"], cwd=root, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-2000:]
