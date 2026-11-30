"""T21: typed AI columns, per-row checks, provenance, daily share/deferral, decisions and undo. Offline only."""
import asyncio
import json
from datetime import timedelta
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session, sessionmaker
from apps.api.main import app
from apps.api.ai_job_models import AIJob
from apps.api.ai_table_models import AICellRun, AITableCellHistory
from apps.api.models import now
from apps.api.services import ai_jobs, ai_table_ai
from apps.api.services.ai_codex import CodexProvider
from apps.api.connectors import codex_cli
from test_ai_tables import client, login, no_external_calls, table, column, add, patch, ROOT

REVIEWS = ['Пришёл раздавленный, упаковка порвана', 'Очень вкусно, возьму ещё', 'Сухой, мало орехов',
           'Нормально', 'Курьер опоздал', 'Сладковато, но съедобно']


def facts_of(prompt):
    return json.loads(prompt[prompt.index('{"rows":'):])


def default_answer(facts):
    kind = facts['kind']
    def value(row):
        if kind == 'classify': return facts['choices'][0]
        if kind == 'tags': return facts['choices'][:1]
        if kind == 'extract': return {f['key']: None for f in facts['fields']} | {facts['fields'][0]['key']: '40'}
        if kind == 'score': return 73
        if kind == 'match_sku': return facts['catalog'][0]['code']
        if kind in ('summarize', 'generate'): return 'Короткая суть'
        return 'Готовый ответ'
    return [{'row_id': r['row_id'], 'value': value(r), 'confidence': 'high', 'reason': 'По тексту отзыва'} for r in facts['rows']]


@pytest.fixture
def mock_codex(monkeypatch):
    state = {'calls': [], 'answer': default_answer}
    monkeypatch.setattr(codex_cli, 'binary', lambda: '/bin/true')
    async def complete(prompt, **kwargs):
        state['calls'].append(prompt)
        return json.dumps(state['answer'](facts_of(prompt)), ensure_ascii=False), {'input_tokens': 10, 'output_tokens': 5}
    monkeypatch.setattr(codex_cli, 'complete', complete)
    return state


def drain():
    sessions = sessionmaker(bind=app.state.engine)
    while True:
        with sessions() as db: job = ai_jobs.claim(db)
        if job is None: break
        asyncio.run(ai_jobs.run(sessions, {'codex': CodexProvider()}, job))


def run(client, identity, **body):
    response = client.post(f'{ROOT}/{identity}/ai-run', json={'column': 'answer', **({'scope': 'empty'} if 'scope' not in body and 'row_ids' not in body else {}), **body})
    assert response.status_code == 202, response.text
    return response.json()


def runs(client, identity, **params):
    return client.get(f'{ROOT}/{identity}/ai-runs', params=params).json()['items']


def cells(client, identity):
    return {r['id']: r['cells'] for r in client.get(f'{ROOT}/{identity}/rows').json()['items']}


def test_kind_validation_rejects_bad_configs(client):
    identity = table(client)['id']; column(client, identity, 'text')
    bad = [{'kind': 'nope', 'inputs': ['text']}, {'kind': 'classify', 'inputs': ['text']},
           {'kind': 'classify', 'inputs': ['missing'], 'choices': ['А']}, {'kind': 'classify', 'inputs': [], 'choices': ['А']},
           {'kind': 'classify', 'inputs': ['text'], 'choices': ['А', 'а']},
           {'kind': 'extract', 'inputs': ['text'], 'fields': [{'key': 'Bad key', 'title': 'Вес'}]},
           {'kind': 'tags', 'inputs': ['text'], 'choices': ['А'], 'max_tags': 11},
           {'kind': 'summarize', 'inputs': ['text'], 'max_length': 5}, {'kind': 'summarize', 'inputs': ['text'], 'auto_accept': 'sometimes'},
           {'kind': 'summarize', 'inputs': ['text'], 'run_filter': [{'key': 'missing', 'op': 'eq', 'value': 'x'}]}]
    for config in bad:
        assert client.post(f'{ROOT}/{identity}/columns', json={'key': 'a', 'title': 'ИИ', 'type': 'ai', 'config': config}).status_code == 422, config


def test_undo_conflicts_row_delete_restore_and_undo_of_undo(client):
    identity = table(client)['id']; column(client, identity)
    rows = add(client, identity, [{'name': 'Один'}, {'name': 'Два'}])
    first = client.patch(f'{ROOT}/{identity}/cells', json={'edits': [{'row_id': rows[0]['id'], 'key': 'name', 'value': 'Один+', 'version': 1},
                                                                    {'row_id': rows[1]['id'], 'key': 'name', 'value': 'Два+', 'version': 1}]}).json()
    later = client.get(f'{ROOT}/{identity}/rows').json()['items'][1]
    patch(client, identity, later, 'name', 'Два++')
    result = client.post(f'{ROOT}/{identity}/undo', json={'change_id': first['change_id']}).json()
    assert result['reverted'] == 1 and result['conflicts'][0]['reason'] == 'Ячейку изменили позже'
    names = sorted(c['name'] for c in cells(client, identity).values())
    assert names == ['Два++', 'Один']
    current = client.get(f'{ROOT}/{identity}/rows').json()['items'][0]
    deleted = client.request('DELETE', f'{ROOT}/{identity}/rows/{current["id"]}', json={'version': current['version']}).json()
    restore = client.post(f'{ROOT}/{identity}/undo', json={'change_id': deleted['change_id']}).json()
    assert restore['restored_rows'] == 1 and len(cells(client, identity)) == 2
    again = client.post(f'{ROOT}/{identity}/undo', json={'change_id': restore['change_id']}).json()
    assert again['removed_rows'] == 1 and len(cells(client, identity)) == 1
    added = client.post(f'{ROOT}/{identity}/rows', json={'rows': [{'cells': {'name': 'Новая'}}]}).json()
    assert client.post(f'{ROOT}/{identity}/undo', json={'change_id': added['change_id']}).json()['removed_rows'] == 1
    assert client.post(f'{ROOT}/{identity}/undo', json={'change_id': 'missing'}).status_code == 404
    history = client.get(f'{ROOT}/{identity}/history').json()['items']
    assert all(h['change_id'] for h in history)


def test_formula_columns_become_report_metrics(client):
    identity = table(client)['id']; column(client, identity, 'price', 'money'); column(client, identity, 'weight', 'number')
    column(client, identity, 'per100', 'formula', {'expression': 'ROUND({price} / {weight} * 100, 0)'})
    column(client, identity, 'label', 'formula', {'expression': 'IF({weight} > 50, "крупный", "мелкий")'})
    column(client, identity, 'total', 'formula', {'expression': '{price} + {price}'})
    catalog = client.get('/v3/reports/catalog', params={'source': 'ai_table:' + identity}).json()
    metrics = {m['key']: m['unit'] for m in catalog['metrics']}
    assert metrics.get('per100') == 'число' and metrics.get('total') == '₽'
    assert 'label' in {d['key'] for d in catalog['dimensions']}


def test_t21_migration_up_down_and_stuck_run_cleanup(tmp_path):
    import importlib.util
    from pathlib import Path
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect, text
    from apps.api.models import Base
    path = Path('apps/api/migrations/versions/t21a1b2c3d4e_ai_tables_v2.py')
    spec = importlib.util.spec_from_file_location('t21migration', path); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    assert module.down_revision == 'b19a1b2c3d4e'  # release 20 follows M19
    engine = create_engine('sqlite:///' + str(tmp_path / 'm.db'))
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        module.op = Operations(MigrationContext.configure(conn)); module.downgrade()
        assert 'change_id' not in {c['name'] for c in inspect(conn).get_columns('ai_table_cell_history')}
        conn.execute(text("INSERT INTO ai_jobs (id, tenant_id, task_code, subject_type, subject_id, requested_by, roles, idempotency_key, status, attempts, created_at, updated_at) "
                          "VALUES ('job', 't', 'table_ai_cell', 'table_batch', 'b', 'u', '[]', 'k', 'failed', 1, '2026-11-18', '2026-11-18')"))
        conn.execute(text("INSERT INTO ai_tables (id, tenant_id, name, description, owner, acl, source_kind, version, created_at, updated_at) VALUES ('t1','t','T','','u','{}','user',1,'2026-11-18','2026-11-18')"))
        conn.execute(text("INSERT INTO ai_table_rows (id, tenant_id, table_id, cells, position, created_by, updated_by, version, created_at, updated_at) VALUES ('r1','t','t1','{}',1,'u','u',1,'2026-11-18','2026-11-18')"))
        conn.execute(text("INSERT INTO ai_table_columns (id, tenant_id, table_id, key, title, type, config, position, width, hidden, version, created_at, updated_at) VALUES ('c1','t','t1','a','A','ai','{}',0,160,0,1,'2026-11-18','2026-11-18')"))
        conn.execute(text("INSERT INTO ai_cell_runs (id, tenant_id, table_id, row_id, column_id, batch_id, status, job_id, prompt_hash, snapshot, requested_by, created_at, updated_at) "
                          "VALUES ('run','t','t1','r1','c1','b','running','job','h','{}','u','2026-11-18','2026-11-18')"))
        module.upgrade()
        assert conn.execute(text("SELECT status FROM ai_cell_runs WHERE id='run'")).scalar() == 'failed'
        conn.execute(text("UPDATE ai_cell_runs SET status='deferred' WHERE id='run'"))
        changes = [c for c in compare_metadata(MigrationContext.configure(conn, opts={'compare_type': True}), Base.metadata)
                   if 'ai_' in repr(c)]
        assert not changes, changes

def enable(client):
    from apps.api.ai_models import AIRouteConfig
    with Session(client.app.state.engine) as db:
        route = db.scalar(select(AIRouteConfig).where(
            AIRouteConfig.tenant_id == 'demo', AIRouteConfig.task_code == 'table_ai_cell',
            AIRouteConfig.data_class == 'internal'))
        if route is None:
            db.add(AIRouteConfig(tenant_id='demo', task_code='table_ai_cell', data_class='internal',
                                 provider='codex', model='codex', region='foreign', enabled=True,
                                 timeout_seconds=60))
        else:
            route.enabled = True
        db.commit()
    login(client, 'head')
