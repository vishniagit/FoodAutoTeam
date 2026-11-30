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
