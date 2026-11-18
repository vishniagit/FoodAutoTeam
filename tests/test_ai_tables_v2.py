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


def enable(client):
    login(client, 'admin')
    assert client.put('/v2/ai/tasks/table_ai_cell', json={'enabled': True, 'version': 0}).status_code in (200, 409)  # 409: already on
    login(client, 'head')


def reviews(client, kind='classify', count=None, extra=None, texts=REVIEWS):
    identity = table(client)['id']; column(client, identity, 'text'); column(client, identity, 'rating', 'number')
    config = {'kind': kind, 'inputs': ['text'], 'instruction': 'Тональность отзыва',
              **({'choices': ['Негатив', 'Нейтрально', 'Позитив']} if kind in ('classify', 'tags') else {}), **(extra or {})}
    ai = column(client, identity, 'answer', 'ai', config)
    rows = add(client, identity, [{'text': t, 'rating': str(i % 5 + 1)} for i, t in enumerate((texts * 10)[:count or len(texts)])])
    enable(client)
    return identity, ai, rows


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


def test_classify_batches_of_50_confidence_reason_and_bulk_accept_high(client, mock_codex):
    identity, _, rows = reviews(client, count=60)
    launched = run(client, identity)
    assert len(launched['items']) == 60 and launched['deferred'] == 0
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(AIJob)) == 2  # 50 + 10 short inputs
    drain()
    items = runs(client, identity)
    assert {r['status'] for r in items} == {'done'} and items[0]['output'] == {'value': 'Негатив', 'confidence': 'high', 'reason': 'По тексту отзыва'}
    assert all('r' + str(i) in mock_codex['calls'][0] for i in (1, 50)) and rows[0]['id'] not in mock_codex['calls'][0]
    decided = client.post(f'{ROOT}/{identity}/ai-runs/accept', json={'filter': {'column': 'answer', 'confidence': 'high'}})
    assert decided.status_code == 200 and len(decided.json()['items']) == 60 and decided.json()['change_id']
    assert {c['answer'] for c in cells(client, identity).values()} == {'Негатив'}


def test_one_bad_row_does_not_drop_the_batch_and_out_of_list_fails(client, mock_codex):
    identity, _, rows = reviews(client)
    def answer(facts):
        items = default_answer(facts)
        for item, row in zip(items, facts['rows']):
            text = json.dumps(row['input'], ensure_ascii=False)
            if REVIEWS[0] in text: item['value'] = 'Восторг'          # not among the choices
            if REVIEWS[1] in text: item['confidence'] = None          # kinds require a confidence
            if REVIEWS[2] in text: item['value'] = 'нейтрально '      # case/space map to the canonical choice
        return items
    mock_codex['answer'] = answer
    run(client, identity); drain()
    by_row = {r['row_id']: r for r in runs(client, identity)}
    assert by_row[rows[0]['id']]['status'] == 'failed' and 'не из списка' in by_row[rows[0]['id']]['error']
    assert by_row[rows[1]['id']]['status'] == 'failed'
    assert by_row[rows[2]['id']]['output']['value'] == 'Нейтрально'
    assert sum(r['status'] == 'done' for r in by_row.values()) == len(REVIEWS) - 2


@pytest.mark.parametrize('mode', ['extra_key', 'foreign_number', 'foreign_row'])
def test_schema_and_number_guard_fail_the_whole_batch(client, mock_codex, mode):
    identity, _, _ = reviews(client)
    def answer(facts):
        items = default_answer(facts)
        if mode == 'extra_key': items[0]['comment'] = 'лишнее'
        if mode == 'foreign_number': items[0]['reason'] = 'Похоже на 987654'
        if mode == 'foreign_row': items[0]['row_id'] = 'r999'
        return items
    mock_codex['answer'] = answer
    run(client, identity); drain()
    assert {r['status'] for r in runs(client, identity)} == {'failed'}


def test_score_allows_0_100_but_reason_numbers_must_come_from_input(client, mock_codex):
    identity, _, rows = reviews(client, 'score', texts=['Вес 40 г, белок 15 г', 'Без цифр'])
    def answer(facts):
        items = default_answer(facts)
        for item, row in zip(items, facts['rows']):
            item['reason'] = 'Белок 15 г — хорошо' if 'белок' in json.dumps(row['input'], ensure_ascii=False) else 'Рост продаж на 37 процентов'
        return items
    mock_codex['answer'] = answer
    run(client, identity); drain()
    by_row = {r['row_id']: r for r in runs(client, identity)}
    assert by_row[rows[0]['id']]['status'] == 'done' and by_row[rows[0]['id']]['output']['value'] == '73'
    assert by_row[rows[1]['id']]['status'] == 'failed' and 'числа' in by_row[rows[1]['id']]['error']


def test_extract_spreads_into_child_columns_keeps_manual_child_and_undo_reverts_together(client, mock_codex):
    identity, ai, rows = reviews(client, 'extract', texts=['Батончик 40 г, белок 15 г'],
                                 extra={'fields': [{'key': 'weight', 'title': 'Вес, г', 'type': 'number'}, {'key': 'protein', 'title': 'Белок', 'type': 'number'}]})
    keys = {c['key'] for c in client.get(f'{ROOT}/{identity}').json()['columns']}
    assert {'answer__weight', 'answer__protein'} <= keys
    mock_codex['answer'] = lambda f: [{'row_id': r['row_id'], 'value': {'weight': '40', 'protein': 15}, 'confidence': 'high', 'reason': 'Из названия'} for r in f['rows']]
    run(client, identity); drain()
    accepted = client.post(f'{ROOT}/{identity}/ai-runs/accept', json={'run_ids': [runs(client, identity)[0]['id']]}).json()
    row = cells(client, identity)[rows[0]['id']]
    assert row['answer'] == {'weight': '40', 'protein': '15'} and row['answer__weight'] == '40' and row['answer__protein'] == '15'
    undone = client.post(f'{ROOT}/{identity}/undo', json={'change_id': accepted['change_id']})
    assert undone.status_code == 200 and undone.json()['reverted'] == 3, undone.text
    row = cells(client, identity)[rows[0]['id']]
    assert row['answer'] is None and row['answer__weight'] is None
    assert runs(client, identity)[0]['status'] == 'done'  # back to review


def test_two_ai_columns_in_one_row_accept_together(client, mock_codex):
    identity, _, rows = reviews(client, count=3)
    column(client, identity, 'summary', 'ai', {'kind': 'summarize', 'inputs': ['text']})
    run(client, identity); run(client, identity, column='summary', scope='empty'); drain()
    ids = [r['id'] for r in runs(client, identity)]
    decided = client.post(f'{ROOT}/{identity}/ai-runs/accept', json={'run_ids': ids})
    assert decided.status_code == 200 and len(decided.json()['items']) == 6 and decided.json()['conflicts'] == []
    # An edit of an unrelated column does not make a proposal stale (fingerprint = inputs only).
    column(client, identity, 'note', 'text')
    row = client.get(f'{ROOT}/{identity}/rows').json()['items'][0]
    assert patch(client, identity, row, 'note', 'Заметка').status_code == 200


def test_ai_value_is_replaced_by_stale_run_but_manual_never(client, mock_codex):
    identity, _, rows = reviews(client, count=2)
    run(client, identity); drain()
    client.post(f'{ROOT}/{identity}/ai-runs/accept', json={'filter': {'column': 'answer'}})
    current = {r['id']: r for r in client.get(f'{ROOT}/{identity}/rows').json()['items']}
    patch(client, identity, current[rows[0]['id']], 'text', 'Всё пришло целым, спасибо')
    patch(client, identity, current[rows[1]['id']], 'answer', 'Позитив')                 # typed by a person
    patch(client, identity, {**current[rows[1]['id']], 'version': current[rows[1]['id']]['version'] + 1}, 'text', 'Изменённый отзыв')
    estimate = client.post(f'{ROOT}/{identity}/ai-estimate', json={'column': 'answer', 'scope': 'stale'}).json()
    assert estimate['rows'] == 1
    mock_codex['answer'] = lambda f: [{**i, 'value': 'Позитив'} for i in default_answer(f)]
    launched = run(client, identity, scope='stale'); drain()
    assert [r['row_id'] for r in launched['items']] == [rows[0]['id']]
    fresh = runs(client, identity, launch=launched['items'][0]['launch_id'])
    assert client.post(f'{ROOT}/{identity}/ai-runs/accept', json={'run_ids': [fresh[0]['id']]}).status_code == 200
    assert cells(client, identity)[rows[0]['id']]['answer'] == 'Позитив'
    selected = client.post(f'{ROOT}/{identity}/ai-estimate', json={'column': 'answer', 'scope': 'selected', 'row_ids': [rows[1]['id']]}).json()
    assert selected['rows'] == 0 and selected['skipped_manual'] == 1


def test_rows_without_input_are_skipped_sample_and_filters(client, mock_codex):
    identity, _, rows = reviews(client, count=12)
    add(client, identity, [{'rating': '1'}])
    estimate = client.post(f'{ROOT}/{identity}/ai-estimate', json={'column': 'answer', 'scope': 'empty'}).json()
    assert estimate['rows'] == 12 and estimate['skipped_empty'] == 1 and estimate['jobs_now'] == 1
    sample = run(client, identity, scope='sample')
    assert len(sample['items']) == 5
    filtered = client.post(f'{ROOT}/{identity}/ai-estimate', json={'column': 'answer', 'scope': 'empty', 'filters': [{'key': 'rating', 'op': 'lte', 'value': '1'}]}).json()
    assert filtered['rows'] == 2  # rating 1 with text: rows 6 and 11 (row 1 is queued by the sample)


def test_daily_share_defers_instead_of_429_and_release_next_day(client, mock_codex, monkeypatch):
    monkeypatch.setenv('AI_JOBS_DAILY_LIMIT', '4')  # share 50 % → 2 table jobs a day
    identity, _, rows = reviews(client, 'summarize', count=60)
    estimate = client.post(f'{ROOT}/{identity}/ai-estimate', json={'column': 'answer', 'scope': 'empty'}).json()
    assert estimate['ready'] and estimate['jobs_now'] == 2 and estimate['jobs_deferred'] == 1
    launched = run(client, identity)
    assert launched['deferred'] == 20 and sum(r['status'] == 'queued' for r in launched['items']) == 40
    drain()
    sessions = sessionmaker(bind=app.state.engine)
    with sessions() as db: assert ai_table_ai.release_deferred(db) == 0  # not before tomorrow
    with sessions() as db:
        for job in db.scalars(select(AIJob)): job.created_at = now() - timedelta(days=2)
        db.commit()
        assert ai_table_ai.release_deferred(db, now() + timedelta(days=1)) == 1
    drain()
    assert {r['status'] for r in runs(client, identity, limit=100)} == {'done'}


def test_deferred_batch_with_changed_input_fails_with_reason(client, mock_codex, monkeypatch):
    monkeypatch.setenv('AI_JOBS_DAILY_LIMIT', '0')
    identity, _, rows = reviews(client, 'summarize', count=1)
    assert run(client, identity)['deferred'] == 1
    patch(client, identity, client.get(f'{ROOT}/{identity}/rows').json()['items'][0], 'text', 'Новый текст')
    monkeypatch.setenv('AI_JOBS_DAILY_LIMIT', '200')
    with sessionmaker(bind=app.state.engine)() as db: ai_table_ai.release_deferred(db, now() + timedelta(days=1))
    failed = runs(client, identity)[0]
    assert failed['status'] == 'failed' and 'Отложенный запуск' in failed['error']


def test_prepare_failure_marks_cells_failed_and_rows_can_run_again(client, mock_codex):
    numbers = ' '.join(str(n) for n in range(600))
    identity, _, rows = reviews(client, 'summarize', texts=[numbers])
    run(client, identity); drain()
    assert runs(client, identity)[0]['status'] == 'failed'
    assert client.post(f'{ROOT}/{identity}/ai-estimate', json={'column': 'answer', 'scope': 'empty'}).json()['rows'] == 1
    with Session(app.state.engine) as db:
        stuck = db.scalar(select(AICellRun)); stuck.status = 'running'; db.commit()
        assert ai_table_ai.sweep_orphans(db) == 1


def test_personal_data_is_masked_before_sending(client, mock_codex):
    identity, _, _ = reviews(client, 'summarize', texts=['Пишите на ivan@example.com или +7 912 345-67-89. ФИО: Иванов Иван'])
    run(client, identity); drain()
    sent = mock_codex['calls'][0]
    assert 'ivan@example.com' not in sent and '345-67-89' not in sent and 'Иванов' not in sent
    assert '[EMAIL]' in sent and '[PHONE]' in sent and '[NAME]' in sent


def test_learned_examples_prefer_values_typed_by_people(client, mock_codex):
    identity, _, rows = reviews(client, extra={'learn_from_accepted': True})
    current = client.get(f'{ROOT}/{identity}/rows').json()['items']
    patch(client, identity, current[0], 'answer', 'Позитив')
    run(client, identity); drain()
    facts = facts_of(mock_codex['calls'][0])
    assert facts['examples'][0]['value'] == 'Позитив' and 'Пришёл раздавленный' in json.dumps(facts['examples'][0], ensure_ascii=False)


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


def test_undo_and_decisions_respect_access(client, mock_codex):
    identity, _, _ = reviews(client, count=2)
    run(client, identity); drain()
    change = client.patch(f'{ROOT}/{identity}/cells', json={'edits': [{'row_id': runs(client, identity)[0]['row_id'], 'key': 'text', 'value': 'X', 'version': 1}]}).json()['change_id']
    login(client, 'viewer')
    assert client.post(f'{ROOT}/{identity}/undo', json={'change_id': change}).status_code == 403
    assert client.post(f'{ROOT}/{identity}/ai-runs/accept', json={'filter': {'column': 'answer'}}).status_code == 403
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(AITableCellHistory).where(AITableCellHistory.change_id == change)) == 1


def test_finance_input_is_not_sent_for_a_reader_without_finance(client, mock_codex):
    identity = table(client)['id']; column(client, identity, 'price', 'money', {'permission': 'finance.read'})
    column(client, identity, 'answer', 'ai', {'kind': 'score', 'inputs': ['price'], 'instruction': 'Дорого ли'})
    add(client, identity, [{'price': 12000}]); enable(client)
    login(client, 'marketplace_manager')
    response = client.post(f'{ROOT}/{identity}/ai-run', json={'column': 'answer', 'scope': 'empty'})
    assert response.status_code == 403 or response.json()['items'] == []
    drain(); assert not mock_codex['calls']


def test_formula_columns_become_report_metrics(client):
    identity = table(client)['id']; column(client, identity, 'price', 'money'); column(client, identity, 'weight', 'number')
    column(client, identity, 'per100', 'formula', {'expression': 'ROUND({price} / {weight} * 100, 0)'})
    column(client, identity, 'label', 'formula', {'expression': 'IF({weight} > 50, "крупный", "мелкий")'})
    column(client, identity, 'total', 'formula', {'expression': '{price} + {price}'})
    catalog = client.get('/v3/reports/catalog', params={'source': 'ai_table:' + identity}).json()
    metrics = {m['key']: m['unit'] for m in catalog['metrics']}
    assert metrics.get('per100') == 'число' and metrics.get('total') == '₽'
    assert 'label' in {d['key'] for d in catalog['dimensions']}


def test_runs_listing_newest_first_and_active_filter(client, mock_codex):
    identity, _, _ = reviews(client, count=3)
    first = run(client, identity, scope='sample')
    assert len(runs(client, identity, active='true')) == 3
    drain()
    assert runs(client, identity, active='true') == []
    assert runs(client, identity, launch=first['items'][0]['launch_id'])[0]['launch_id'] == first['items'][0]['launch_id']


def test_stand_mock_answers_pass_the_real_schema_and_checks(client, mock_codex):
    from apps.api.services.ai_table_mock import answer
    for kind, extra in (('classify', {}), ('tags', {}), ('summarize', {}), ('score', {}),
                        ('extract', {'fields': [{'key': 'brand', 'title': 'Бренд'}, {'key': 'weight', 'title': 'Вес', 'type': 'number'}]})):
        identity, _, _ = reviews(client, kind, count=3, extra=extra)
        mock_codex['answer'] = lambda facts: answer(json.dumps(facts, ensure_ascii=False))['items']
        run(client, identity); drain()
        assert {r['status'] for r in runs(client, identity)} == {'done'}, kind
        ai_table_ai.BatchOutput.model_validate(answer(mock_codex['calls'][-1][mock_codex['calls'][-1].index('{"rows":'):]), strict=True)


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
