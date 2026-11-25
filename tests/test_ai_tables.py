"""P8 contracts and business behavior; no provider/network calls are permitted."""
import asyncio
import json
from datetime import date
from pathlib import Path
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, func
from sqlalchemy.orm import Session, sessionmaker
from apps.api.main import app
from apps.api.models import Audit, SKU
from apps.api.ai_table_models import AITableRow, AITableCellHistory, AICellRun, AITable
from apps.api.ai_job_models import AIJob
from apps.api.calculation_models import ProductCostVersion
from apps.api.security import actor, ROLES
from apps.api.services import ai_table_formula as formulas, ai_table_sources, ai_table_import, ai_jobs
from apps.api.services.ai_codex import CodexProvider
from apps.api.connectors import codex_cli
from test_api import client, login

ROOT = '/v3/tables'
CHECKLIST = Path('/home/vishnia/Foodautoteam-wt/fixtures/PnL_SlimTeam_cheklist 3.xlsx')


@pytest.fixture(autouse=True)
def no_external_calls(monkeypatch):
    import httpx
    def forbidden(*args, **kwargs): raise AssertionError('External HTTP/Codex calls are forbidden in P8 tests')
    async def async_forbidden(*args, **kwargs): forbidden()
    monkeypatch.setattr(httpx.AsyncClient, 'send', async_forbidden)
    monkeypatch.setattr(codex_cli, 'complete', async_forbidden)
    ai_table_sources.CACHE.clear()


def table(client, acl=None):
    login(client, 'head')
    response = client.post(ROOT, json={'name': 'Тестовая таблица', 'acl': acl if acl is not None else {'read': list(ROLES), 'write': [r for r in ROLES if r != 'viewer']}})
    assert response.status_code == 201, response.text
    return response.json()


def column(client, identity, key='name', kind='text', config=None):
    response = client.post(f'{ROOT}/{identity}/columns', json={'key': key, 'title': key, 'type': kind, 'config': config or {}})
    assert response.status_code == 201, response.text
    return response.json()


def add(client, identity, values):
    response = client.post(f'{ROOT}/{identity}/rows', json={'rows': [{'cells': v} for v in values]})
    assert response.status_code == 201, response.text
    return response.json()['items']


def patch(client, identity, row, key, value, version=None):
    return client.patch(f'{ROOT}/{identity}/cells', json={'edits': [{'row_id': row['id'], 'key': key, 'value': value, 'version': version or row['version']}]})


@pytest.mark.parametrize(('expression', 'cells', 'expected'), [
    ('2+3*4', {}, '14'), ('(2+3)*4', {}, '20'), ('-{n}/2', {'n': '5'}, '-2.5'),
    ('IF({n}>2, ROUND({n}/3,2), 1/0)', {'n': '10'}, '3.33'),
    ('IF(AND({n}>0,OR(FALSE,TRUE)),"да","нет")', {'n': 2}, 'да'),
    ('SUM({items})+AVG({items})', {'items': ['1', '2', '3']}, '8'),
    ('ROUND(1.005, 2)', {}, '1.01'), ('IF({x}=NULL,"пусто","есть")', {}, 'пусто'),
])
def test_formulas(expression, cells, expected):
    assert formulas.evaluate(expression, cells.get) == expected


@pytest.mark.parametrize('expression', ['1/0', '{x}+1', '__import__("os")', 'x.y', 'open("/etc/passwd")',
                                           '1; DROP TABLE skus', '9**9', 'SUM([1,2])', 'ROUND(2,1000000)', '(' * 60 + '1' + ')' * 60])
def test_formula_errors_and_injections_are_cell_text(expression):
    assert formulas.evaluate(expression, {}.get).startswith('#ОШИБКА')


def test_empty_crud_versions_and_history(client):
    t = table(client); identity = t['id']
    assert client.get(f'{ROOT}/{identity}/rows').json()['items'] == []
    c = column(client, identity)
    r = add(client, identity, [{'name': 'Первое'}, {}])
    assert r[1]['cells']['name'] is None and 'нет данных' in r[1]['missing']['name']
    changed = patch(client, identity, r[0], 'name', 'Новое')
    assert changed.status_code == 200 and changed.json()['items'][0]['version'] == 2
    stale = patch(client, identity, r[0], 'name', 'Устаревшее')
    assert stale.status_code == 409 and stale.json()['detail']['current']['value'] == 'Новое'
    assert client.get(f'{ROOT}/{identity}/history').json()['items'][0]['after'] == {'value': 'Новое'}
    current = client.get(f'{ROOT}/{identity}').json()
    assert client.patch(f'{ROOT}/{identity}', json={'name': 'Новое имя', 'version': 1}).status_code == 409
    renamed = client.patch(f'{ROOT}/{identity}', json={'name': 'Новое имя', 'version': current['version']})
    assert renamed.status_code == 200
    assert client.patch(f'{ROOT}/{identity}/columns/{c["id"]}', json={**{k:v for k,v in c.items() if k != 'id'}, 'title': 'Заголовок'}).status_code == 200
    assert client.request('DELETE', f'{ROOT}/{identity}/rows/{r[1]["id"]}', json={'version': 1}).status_code == 200
    assert client.request('DELETE', f'{ROOT}/{identity}/columns/{c["id"]}', json={'version': 2}).status_code == 200
    current = client.get(f'{ROOT}/{identity}').json()
    assert client.request('DELETE', f'{ROOT}/{identity}', json={'version': current['version']}).status_code == 200
    assert client.get(f'{ROOT}/{identity}').status_code == 404
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(AITableCellHistory).where(AITableCellHistory.column_key != '__row__')) == 2
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'table_changed')) >= 7


def operations(identity, column_id='column', view_id='view', row_id='row'):
    path = f'{ROOT}/{identity}'
    return [
        ('GET',ROOT,None), ('POST',ROOT,{'name':'Таблица'}), ('GET',path,None),
        ('PATCH',path,{'name':'Таблица','version':1}), ('DELETE',path,{'version':1}),
        ('GET',path+'/columns',None), ('POST',path+'/columns',{'key':'new','title':'Новая'}),
        ('PATCH',path+'/columns/'+column_id,{'key':'name','title':'Название','version':1}),
        ('DELETE',path+'/columns/'+column_id,{'version':1}),
        ('GET',path+'/views',None), ('POST',path+'/views',{'name':'Вид'}),
        ('PATCH',path+'/views/'+view_id,{'name':'Вид','version':1}), ('DELETE',path+'/views/'+view_id,{'version':1}),
        ('GET',path+'/rows',None), ('POST',path+'/rows',{'rows':[{'cells':{'name':'X'}}]}),
        ('DELETE',path+'/rows/'+row_id,{'version':1}),
        ('PATCH',path+'/cells',{'edits':[{'row_id':row_id,'key':'name','value':'X','version':1}]}),
        ('GET',path+'/history',None), ('POST',path+'/ai-run',{'column':'answer','all_empty':True}),
        ('GET',path+'/ai-runs',None), ('POST',path+'/ai-runs/accept',{'run_ids':['run']}),
        ('GET',path+'/export.xlsx',None),
        ('PUT',path+'/binding',{'version':1,'columns':{}}),
        ('POST',path+'/binding/preview',{'effective_on':'2026-11-14'}),
        ('POST',path+'/binding/apply',{'effective_on':'2026-11-14','fingerprint':'a'*64,'request_key':str(uuid4()),'codes':['ST-001']}),
    ]


def test_every_endpoint_requires_authentication(client):
    for method, path, body in operations('missing'):
        response = client.request(method,path,**({'json':body} if body is not None else {}))
        assert response.status_code == 401, (method,path,response.text)
    assert client.post(ROOT+'/import',params={'filename':'x.csv'},content=b'a\nb').status_code == 401
    preview = ai_table_import.preview(b'a\nb','x.csv')
    assert client.post(ROOT+'/import/apply',json={'name':'X','preview':preview['preview'],'preview_hash':preview['preview_hash']}).status_code == 401


def test_every_mutation_denies_read_only_role(client):
    identity = table(client)['id']; c = column(client,identity)
    r = add(client,identity,[{'name':'Исходное'}])[0]
    v = client.post(f'{ROOT}/{identity}/views',json={'name':'Вид'}).json()
    login(client,'viewer')
    for method,path,body in operations(identity,c['id'],v['id'],r['id']):
        if method == 'GET':
            assert client.get(path).status_code == 200, path
        else:
            response = client.request(method,path,json=body)
            assert response.status_code == 403, (method,path,response.text)


def test_audit_failure_rolls_back_cells_and_history(client,monkeypatch):
    from apps.api.services import ai_tables
    identity = table(client)['id']; column(client,identity)
    r = add(client,identity,[{'name':'До'}])[0]
    def failure(*args,**kwargs): raise RuntimeError('Synthetic audit failure')
    monkeypatch.setattr(ai_tables,'log',failure)
    with pytest.raises(RuntimeError,match='Synthetic audit failure'): patch(client,identity,r,'name','После')
    with Session(app.state.engine) as db:
        assert db.get(AITableRow,r['id']).cells['name'] == 'До'
        assert db.scalar(select(func.count()).select_from(AITableCellHistory).where(AITableCellHistory.row_id == r['id'], AITableCellHistory.column_key != '__row__')) == 1


def test_server_filter_sort_cursor_views_and_atomic_batch(client):
    identity = table(client)['id']; column(client, identity); column(client, identity, 'n', 'number')
    rows = add(client, identity, [{'name': 'Значение %', 'n': str(n)} for n in range(12)])
    filters = [{'key': 'n', 'op': 'gte', 'value': '2'}]; sorts = [{'key': 'n', 'direction': 'desc'}]
    params = {'filters': json.dumps(filters), 'sorts': json.dumps(sorts), 'limit': 3}
    first = client.get(f'{ROOT}/{identity}/rows', params=params).json()
    assert [r['cells']['n'] for r in first['items']] == ['11', '10', '9']
    second = client.get(f'{ROOT}/{identity}/rows', params={**params, 'cursor': first['next_cursor']}).json()
    assert [r['cells']['n'] for r in second['items']] == ['8', '7', '6']
    assert client.get(f'{ROOT}/{identity}/rows', params={'filters': '[', 'limit': 3}).status_code == 422
    assert client.get(f'{ROOT}/{identity}/rows', params={'cursor': 'invalid'}).status_code == 422
    assert client.get(f'{ROOT}/{identity}/rows', params={'limit': 501}).status_code == 422
    for kind in ('grid', 'kanban', 'gallery', 'chart'):
        view = client.post(f'{ROOT}/{identity}/views', json={'name': kind, 'kind': kind, 'filters': filters, 'sorts': sorts, 'group_by': 'name'})
        assert view.status_code == 201
        v = view.json()
        assert len(client.get(f'{ROOT}/{identity}/rows', params={'view_id': v['id']}).json()['items']) == 10
        assert client.patch(f'{ROOT}/{identity}/views/{v["id"]}', json={'name': 'Вид', 'version': 1}).status_code == 200
        assert client.request('DELETE', f'{ROOT}/{identity}/views/{v["id"]}', json={'version': 1}).status_code == 409
        assert client.request('DELETE', f'{ROOT}/{identity}/views/{v["id"]}', json={'version': 2}).status_code == 200
    response = client.patch(f'{ROOT}/{identity}/cells', json={'edits': [
        {'row_id': rows[0]['id'], 'key': 'n', 'value': '100', 'version': 1},
        {'row_id': rows[1]['id'], 'key': 'n', 'value': '100', 'version': 9}]})
    assert response.status_code == 409
    assert client.get(f'{ROOT}/{identity}/rows').json()['items'][0]['cells']['n'] == '0'
    patch(client, identity, rows[0], 'n', '200')
    assert client.get(f'{ROOT}/{identity}/rows', params={**params, 'cursor': first['next_cursor']}).status_code == 409


def test_derived_filter_keeps_row_order_and_allows_id_column(client):
    identity = table(client)['id']
    column(client,identity,'id'); column(client,identity,'n','number')
    column(client,identity,'double','formula',{'expression':'{n}*2'})
    created = add(client,identity,[{'id':'Первый','n':'10'},{'id':'Второй','n':'2'}])
    result = client.get(f'{ROOT}/{identity}/rows',params={'filters':json.dumps([{'key':'double','op':'gte','value':'1'}])})
    assert result.status_code == 200 and [r['id'] for r in result.json()['items']] == [r['id'] for r in created]
    sorted_result = client.get(f'{ROOT}/{identity}/rows',params={'sorts':json.dumps([{'key':'double','direction':'asc'}])})
    assert [r['cells']['id'] for r in sorted_result.json()['items']] == ['Второй','Первый']


def test_types_formulas_and_product_lookup(client):
    identity = table(client)['id']
    column(client, identity, 'cost', 'money'); column(client, identity, 'n', 'number')
    column(client, identity, 'done', 'checkbox'); column(client, identity, 'day', 'date')
    column(client, identity, 'tag', 'select', {'choices': ['A', 'B']})
    column(client, identity, 'tags', 'multiselect', {'choices': ['A', 'B']})
    column(client, identity, 'share', 'percent')
    column(client, identity, 'total', 'formula', {'expression': 'ROUND({cost}*{n}, 0)'})
    column(client, identity, 'sku', 'link', {'target': 'product'})
    column(client, identity, 'sku_name', 'lookup', {'link_column': 'sku', 'field': 'name'})
    column(client, identity, 'sku_cost', 'lookup', {'link_column': 'sku', 'field': 'cost'})
    with Session(app.state.engine) as db: sku = db.scalar(select(SKU).where(SKU.code == 'ST-001'))
    rows = add(client, identity, [{'cost': 10001, 'n': '2', 'done': True, 'day': '2026-11-14', 'tag': 'A', 'tags': ['A', 'B'], 'sku': sku.id, 'share': '5.25'}])
    assert rows[0]['cells']['total'] == '20002' and rows[0]['cells']['sku_name'] == sku.name
    assert rows[0]['cells']['sku_cost'] == 21500
    filtered = client.get(f'{ROOT}/{identity}/rows',params={'filters':json.dumps([{'key':'total','op':'gt','value':'20000'}])})
    assert filtered.status_code == 200 and len(filtered.json()['items']) == 1
    assert patch(client, identity, rows[0], 'cost', 1.5).status_code == 422
    assert patch(client, identity, rows[0], 'tag', 'C').status_code == 422
    assert patch(client, identity, rows[0], 'done', 1).status_code == 422
    assert patch(client, identity, rows[0], 'day', '14.11.2026').status_code == 422
    assert patch(client, identity, rows[0], 'total', '20').status_code == 422
    assert patch(client, identity, rows[0], 'sku', 'foreign').status_code == 404
    login(client, 'designer')
    assert client.get(f'{ROOT}/{identity}/rows').json()['items'][0]['cells']['sku_cost'] is None
    assert not [h for h in client.get(f'{ROOT}/{identity}/history').json()['items'] if h['column_key'] == 'sku_cost']
    denied = patch(client,identity,rows[0],'sku_cost',1,version=99)
    assert denied.status_code == 403 and '21500' not in denied.text


def test_acl_cross_tenant_and_read_only(client):
    identity = table(client, {'read': ['designer'], 'write': ['head']})['id']; column(client, identity)
    row = add(client, identity, [{'name': 'Секрет'}])[0]
    login(client, 'designer')
    assert client.get(f'{ROOT}/{identity}/rows').status_code == 200
    assert patch(client, identity, row, 'name', 'Нельзя').status_code == 403
    assert client.post(f'{ROOT}/{identity}/columns', json={'key': 'x', 'title': 'x'}).status_code == 403
    login(client, 'marketplace_manager')
    assert identity not in [t['id'] for t in client.get(ROOT).json()['items']]
    assert client.get(f'{ROOT}/{identity}').status_code == 403
    app.dependency_overrides[actor] = lambda: {'id': 'foreign-user', 'tenant_id': 'other', 'roles': ['admin']}
    try:
        assert client.get(f'{ROOT}/{identity}').status_code == 404
        assert client.get(f'{ROOT}/{identity}/rows').status_code == 404
        assert client.patch(f'{ROOT}/{identity}/cells', json={'edits': [{'row_id': row['id'], 'key': 'name', 'value': 'X', 'version': 1}]}).status_code == 404
    finally: app.dependency_overrides.pop(actor)
    login(client, 'viewer')
    assert client.post(ROOT, json={'name': 'Нельзя'}).status_code == 403
    assert client.post(ROOT + '/import', params={'filename': 'x.csv'}, content=b'a\nb').status_code == 403


def test_cross_table_lookup_and_history_keep_original_field_rights(client):
    target = table(client)['id']
    column(client,target,'sku','link',{'target':'product'})
    column(client,target,'cost','lookup',{'link_column':'sku','field':'cost'})
    with Session(app.state.engine) as db: sku_id=db.scalar(select(SKU.id).where(SKU.code=='ST-001'))
    target_row=add(client,target,[{'sku':sku_id}])[0]
    parent=table(client)['id']
    column(client,parent,'source','link',{'target':'row','table_id':target})
    column(client,parent,'copied_cost','lookup',{'link_column':'source','field':'cost'})
    row=add(client,parent,[{'source':target_row['id']}])[0]
    assert row['cells']['copied_cost']==21500
    login(client,'designer')
    assert client.get(f'{ROOT}/{parent}/rows').json()['items'][0]['cells']['copied_cost'] is None
    assert not [r for r in client.get(f'{ROOT}/{parent}/history').json()['items'] if r['column_key']=='copied_cost']


@pytest.mark.parametrize('source', list(ai_table_sources.SOURCES))
def test_system_sources_empty_null_cache_and_read_only(client, source):
    login(client, 'admin')
    identity = 'system:' + source
    assert client.get(f'{ROOT}/{identity}').status_code == 200
    response = client.get(f'{ROOT}/{identity}/rows')
    assert response.status_code == 200, response.text
    if source != 'products': assert response.json()['items'] == [] and 'нет данных' in response.json()['reason']
    size = len(ai_table_sources.CACHE)
    assert client.get(f'{ROOT}/{identity}/rows').status_code == 200 and len(ai_table_sources.CACHE) == size
    assert client.post(f'{ROOT}/{identity}/rows', json={'rows': [{'cells': {}}]}).status_code == 403
    assert client.patch(f'{ROOT}/{identity}', json={'name': 'Нельзя', 'version': 1}).status_code == 403


def checklist_preview(client):
    if not CHECKLIST.is_file(): pytest.skip('Owner checklist fixture is unavailable')
    response = client.post(ROOT + '/import', params={'filename': CHECKLIST.name, 'sheet': 'Себестоимость SKU'}, content=CHECKLIST.read_bytes())
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['row_count'] == 98 and result['preview']['header_row'] == 4 and not result['preview']['errors']
    return result


def test_real_checklist_98_rows_and_xlsx_roundtrip(client):
    login(client, 'head'); preview = checklist_preview(client)
    types = {c['key']: c['type'] for c in preview['preview']['columns']}
    assert types['sku'] == 'text' and types['purchase'] == 'money' and types['confirmed'] == 'checkbox'
    applied = client.post(ROOT + '/import/apply', json={'name': 'Себестоимость SKU', 'preview': preview['preview'], 'preview_hash': preview['preview_hash']})
    assert applied.status_code == 201, applied.text
    identity = applied.json()['id']; rows = client.get(f'{ROOT}/{identity}/rows').json()['items']
    assert len(rows) == 98 and rows[0]['cells']['purchase'] == 39600 and rows[0]['cells']['delivery'] == 0
    assert rows[0]['cells']['confirmed'] is False
    exported = client.get(f'{ROOT}/{identity}/export.xlsx')
    assert exported.status_code == 200
    again = ai_table_import.preview(exported.content, 'roundtrip.xlsx')
    assert again['row_count'] == 98 and not again['preview']['errors']
    assert again['preview']['rows'][0]['cells']['purchase'] == 39600
    bad = {**preview['preview'], 'header_row': 1}
    assert client.post(ROOT + '/import/apply', json={'name': 'Ошибка', 'preview': bad, 'preview_hash': preview['preview_hash']}).status_code == 409


def test_csv_import_sheet_errors_and_no_formula_execution(client):
    login(client, 'head')
    raw = 'Название;Цена ₽;Подтверждено\n=HYPERLINK("evil");12,34;Да\n'.encode()
    result = client.post(ROOT + '/import', params={'filename': 'test.csv'}, content=raw).json()
    assert result['preview']['rows'][0]['cells']['col_b'] == 1234
    assert result['preview']['rows'][0]['cells']['col_a'].startswith('=HYPERLINK')
    assert client.post(ROOT + '/import', params={'filename': 'bad.xlsx'}, content=b'bad zip').status_code == 422
    assert client.post(ROOT + '/import', params={'filename': 'test.csv', 'sheet': 'missing'}, content=raw).status_code == 422


def test_import_infers_date_percent_and_boolean():
    result = ai_table_import.preview('Дата;Доля %;Проверено\n2026-11-14;12,5%;Да\n'.encode(),'types.csv')['preview']
    assert [c['type'] for c in result['columns']] == ['date','percent','checkbox']
    assert result['rows'][0]['cells'] == {'col_a':'2026-11-14','col_b':'12.5','col_c':True}
    assert not result['errors']


def cost_table(client):
    identity = table(client)['id']
    for key, kind in [('sku','text'), ('purchase','money'), ('delivery','money'), ('packaging','money'), ('confirmed','checkbox')]: column(client, identity, key, kind)
    t = client.get(f'{ROOT}/{identity}').json()
    response = client.put(f'{ROOT}/{identity}/binding', json={'version': t['version'], 'columns': {k:k for k in ('sku','purchase','delivery','packaging','confirmed')}})
    assert response.status_code == 200, response.text
    return identity


def test_product_cost_preview_apply_idempotency_and_null_components(client):
    identity = cost_table(client)
    add(client, identity, [{'sku':'ST-001','purchase':21000,'delivery':500,'packaging':100,'confirmed':True},
                           {'sku':'ST-002','purchase':10000,'delivery':0,'packaging':None,'confirmed':True},
                           {'sku':'ST-003','purchase':10000,'delivery':0,'packaging':0,'confirmed':False}])
    preview = client.post(f'{ROOT}/{identity}/binding/preview', json={'effective_on': '2026-11-14'})
    assert preview.status_code == 200, preview.text
    data = preview.json(); assert len(data['items']) == 1 and len(data['skipped']) == 2
    assert data['items'][0]['cost'] == '216.000000' and data['items'][0]['state'] == 'changed'
    body = {'effective_on':'2026-11-14','fingerprint':data['fingerprint'],'request_key':str(uuid4()),'codes':['ST-001']}
    applied = client.post(f'{ROOT}/{identity}/binding/apply', json=body)
    assert applied.status_code == 200, applied.text
    assert applied.json()['applied'] == 1
    assert client.post(f'{ROOT}/{identity}/binding/apply', json=body).json()['unchanged'] is True
    with Session(app.state.engine) as db:
        cost = db.scalar(select(ProductCostVersion))
        assert str(cost.unit_cost) == '216.000000'
        assert db.scalar(select(Audit.id).where(Audit.action == 'calculation.unit_costs_applied'))
    login(client, 'designer')
    assert client.post(f'{ROOT}/{identity}/binding/preview', json={'effective_on':'2026-11-14'}).status_code == 403


@pytest.fixture
def mock_codex(monkeypatch):
    state = {'calls': [], 'mode': 'good'}
    monkeypatch.setattr(codex_cli, 'binary', lambda: '/bin/true')
    async def complete(prompt, **kwargs):
        state['calls'].append(prompt)
        facts = json.loads(prompt[prompt.index('{"rows":'):])
        rows = [{'row_id': r['row_id'], 'value': 'Готовый ответ'} for r in facts['rows']]
        if state['mode'] == 'wrong_rows': rows[0]['row_id'] = 'foreign'
        if state['mode'] == 'wrong_type': rows[0]['value'] = {'bad':True}
        return json.dumps(rows, ensure_ascii=False), {'input_tokens':10, 'output_tokens':5}
    monkeypatch.setattr(codex_cli, 'complete', complete)
    return state


def drain():
    sessions = sessionmaker(bind=app.state.engine)
    while True:
        with sessions() as db: job = ai_jobs.claim(db)
        if job is None: break
        asyncio.run(ai_jobs.run(sessions, {'codex': CodexProvider()}, job))


def ai_table(client, auto=False, count=50):
    identity = table(client)['id']; column(client, identity)
    column(client, identity, 'answer', 'ai', {'prompt':'Обработай {name}', 'result_type':'text', 'auto_accept':auto})
    rows = add(client, identity, [{'name':'Строка'} for _ in range(count)])
    login(client, 'admin')
    assert client.put('/v2/ai/tasks/table_ai_cell', json={'enabled':True,'version':0}).status_code == 200
    login(client, 'head')
    return identity, rows


def test_ai_50_rows_batches_gateway_proposals_accept_and_manual_value(client, mock_codex):
    identity, rows = ai_table(client)
    requested = client.post(f'{ROOT}/{identity}/ai-run', json={'column':'answer','all_empty':True})
    assert requested.status_code == 202, requested.text
    assert len(requested.json()['items']) == 50
    assert client.post(f'{ROOT}/{identity}/ai-run', json={'column':'answer','all_empty':True}).json()['items'] == []
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(AIJob)) == 3
    drain()
    assert len(mock_codex['calls']) == 3
    runs = client.get(f'{ROOT}/{identity}/ai-runs').json()['items']
    assert len(runs) == 50 and {r['status'] for r in runs} == {'done'}
    assert client.get(f'{ROOT}/{identity}/rows').json()['items'][0]['cells']['answer'] is None
    assert patch(client, identity, rows[0], 'answer', 'Ручной ответ').status_code == 200
    manual = next(r for r in runs if r['row_id'] == rows[0]['id'])
    assert client.post(f'{ROOT}/{identity}/ai-runs/accept', json={'run_ids':[manual['id']]}).status_code == 409
    other = next(r for r in runs if r['row_id'] == rows[1]['id'])
    accepted = client.post(f'{ROOT}/{identity}/ai-runs/accept', json={'run_ids':[other['id']]})
    assert accepted.status_code == 200 and accepted.json()['items'][0]['status'] == 'accepted'
    assert client.post(f'{ROOT}/{identity}/ai-runs/accept', json={'run_ids':[manual['id']], 'decision':'rejected'}).status_code == 200


@pytest.mark.parametrize('mode', ['wrong_rows', 'wrong_type'])
def test_ai_bad_schema_fails_every_cell(client, mock_codex, mode):
    identity, _ = ai_table(client, count=2); mock_codex['mode'] = mode
    client.post(f'{ROOT}/{identity}/ai-run', json={'column':'answer','all_empty':True}); drain()
    runs = client.get(f'{ROOT}/{identity}/ai-runs').json()['items']
    assert {r['status'] for r in runs} == {'failed'}
    assert all(r['error'] for r in runs)


def test_ai_auto_accept_and_stale_source(client, mock_codex):
    identity, rows = ai_table(client, auto=True, count=2)
    client.post(f'{ROOT}/{identity}/ai-run', json={'column':'answer','all_empty':True}); drain()
    assert {r['status'] for r in client.get(f'{ROOT}/{identity}/ai-runs').json()['items']} == {'accepted'}
    assert client.get(f'{ROOT}/{identity}/rows').json()['items'][0]['cells']['answer'] == 'Готовый ответ'


def test_ai_stale_queued_input_and_disabled_task(client, mock_codex):
    identity = table(client)['id']; column(client, identity)
    column(client, identity, 'answer', 'ai', {'prompt':'Текст {name}'})
    rows = add(client, identity, [{'name':'Первый'}])
    assert client.post(f'{ROOT}/{identity}/ai-run', json={'column':'answer','all_empty':True}).status_code == 409
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(AICellRun)) == 0
    login(client, 'admin'); client.put('/v2/ai/tasks/table_ai_cell', json={'enabled':True,'version':0}); login(client, 'head')
    assert client.post(f'{ROOT}/{identity}/ai-run', json={'column':'answer','all_empty':True}).status_code == 202
    patch(client, identity, rows[0], 'name', 'Изменённый'); drain()
    assert not mock_codex['calls']
    assert client.get(f'{ROOT}/{identity}/ai-runs').json()['items'][0]['status'] == 'failed'


def test_ai_gateway_budget_failure_finishes_cells_without_provider(client,mock_codex):
    from apps.api.ai_models import AIBudget
    identity,_ = ai_table(client,count=2)
    assert client.post(f'{ROOT}/{identity}/ai-run',json={'column':'answer','all_empty':True}).status_code == 202
    with Session(app.state.engine) as db:
        for budget in db.scalars(select(AIBudget)):
            budget.monthly_limit = 0; budget.monthly_limit_units = 0
        db.commit()
    drain()
    assert not mock_codex['calls']
    runs = client.get(f'{ROOT}/{identity}/ai-runs').json()['items']
    assert {r['status'] for r in runs} == {'failed'} and all('Бюджет' in r['error'] for r in runs)


def test_long_ai_inputs_reduce_batch_instead_of_truncation(client,mock_codex):
    identity,rows = ai_table(client,count=5)
    for row in rows: assert patch(client,identity,row,'name','Длинный текст. '*400).status_code == 200
    queued = client.post(f'{ROOT}/{identity}/ai-run',json={'column':'answer','all_empty':True})
    assert queued.status_code == 202 and len(queued.json()['items']) == 5
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(AIJob)) > 1
    drain()
    assert all(len(prompt)<20000 for prompt in mock_codex['calls'])
    assert {r['status'] for r in client.get(f'{ROOT}/{identity}/ai-runs').json()['items']} == {'done'}


def test_expense_source_cache_preserves_payroll_boundary_and_expires(client,monkeypatch):
    import hashlib
    from types import SimpleNamespace
    from apps.api.opex_models import OpexEntry,CashPayrollGrant
    from apps.api.services.marketplace_reports import today
    person = {'id':'synthetic-oidc','tenant_id':'demo','roles':['admin'],'demo':False}
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=today(),amount='100',category='Зарплата',category_code='salary',kind='salary',created_by=person['id']))
        db.commit()
    app.dependency_overrides[actor] = lambda: person
    try:
        assert client.get(ROOT+'/system:expenses/rows').json()['items'] == []
        with Session(app.state.engine) as db:
            grant = CashPayrollGrant(tenant_id='demo',subject_hash=hashlib.sha256(person['id'].encode()).hexdigest(),source_ref='synthetic-test')
            db.add(grant); db.commit(); grant_id=grant.id
        result = client.get(ROOT+'/system:expenses/rows').json()
        assert len(result['items']) == 1 and result['items'][0]['cells']['amount'] == 10000
        with Session(app.state.engine) as db:
            db.delete(db.get(CashPayrollGrant,grant_id)); db.commit()
        assert client.get(ROOT+'/system:expenses/rows').json()['items'] == []
        old = min(value[0] for value in ai_table_sources.CACHE.values())
        monkeypatch.setattr(ai_table_sources,'time',SimpleNamespace(monotonic=lambda:old+301))
        assert client.get(ROOT+'/system:expenses/rows').json()['items'] == []
        assert max(value[0] for value in ai_table_sources.CACHE.values()) == old+301
    finally: app.dependency_overrides.pop(actor)


def test_sse_events_are_scoped_and_schema_is_clean(client):
    from starlette.requests import Request
    from apps.api.domains.platform_v3.events import snapshot
    from apps.api.models import now
    identity = table(client)['id']; column(client, identity)
    add(client, identity, [{'name':'Содержимое не должно быть в SSE'}])
    cookie = client.cookies.get('slim_session')
    request = Request({'type':'http','app':app,'method':'GET','path':'/v3/events','query_string':b'', 'headers':[(b'cookie', ('slim_session='+cookie).encode())]})
    from datetime import timedelta
    events = snapshot(request, now()-timedelta(minutes=5))
    table_events = [e for e in events if e[0] == 'table_changed']
    assert table_events and all(e[3]['table_id'] == identity for e in table_events)
    assert all(e[3]['actor'] == client.get('/v3/me').json()['id'] for e in table_events)
    assert 'Содержимое' not in json.dumps(table_events, ensure_ascii=False)
    config = Config('alembic.ini')
    with app.state.engine.begin() as connection:
        config.attributes['connection'] = connection
        command.check(config)
    schema = app.openapi()
    assert '/v3/tables/{identity}/cells' in schema['paths']
    assert schema['paths']['/v3/tables/{identity}/rows']['get']['responses']['200']['content']['application/json']['schema']['$ref'].endswith('/RowsPage')
    assert 'attention_total' in schema['components']['schemas']['RowsPage']['required']


def test_f6b_ai_estimate_counts_rows_batches_budget_and_names(client):
    t=table(client);identity=t['id']
    column(client,identity,'name')
    column(client,identity,'answer','ai',{'prompt':'Опиши {name}','result_type':'text'})
    rows=add(client,identity,[{'name':f'Название {i}'} for i in range(21)])
    response=client.post(f'{ROOT}/{identity}/ai-estimate',json={'column':'answer','all_empty':True})
    assert response.status_code==200,response.text
    data=response.json()
    assert data['rows']==21 and data['batches']==2 and data['estimated_cost']=='0.02'
    assert data['budget_remaining']=='1000.0000'
    assert client.get(f'{ROOT}/{identity}/ai-runs').json()['items']==[]
    assert client.post(f'{ROOT}/{identity}/ai-estimate',json={'column':'missing','all_empty':True}).status_code==422
    assert client.post(f'{ROOT}/missing/ai-estimate',json={'column':'answer','all_empty':True}).status_code==404
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(AIJob))==0
        db.add(AICellRun(tenant_id=t['tenant_id'] if 'tenant_id' in t else 'demo',table_id=identity,row_id=rows[0]['id'],column_id=client.get(f'{ROOT}/{identity}').json()['columns'][1]['id'],batch_id='fixture',requested_by='fixture',status='done',output={'value':'Текст'},prompt_hash='fixture',snapshot={}))
        db.commit()
    result=client.get(f'{ROOT}/{identity}/ai-runs')
    assert result.status_code==200,result.text
    assert result.json()['items'][0]['row_name']=='Название 0'
