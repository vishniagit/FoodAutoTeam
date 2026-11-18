"""Integration checks require a P8-owned disposable cluster, never production."""
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path
from threading import Barrier
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from apps.api import ai_table_schemas as s
from apps.api.models import SKU, Audit
from apps.api.ai_table_models import AITableRow, AITableCellHistory
from apps.api.calculation_models import ProductCostVersion
from apps.api.services import ai_tables as tables, ai_table_import as files, ai_table_costs as costs


@pytest.fixture(scope='module')
def engine():
    raw, directory = os.getenv('P8_TEST_DATABASE_URL'), os.getenv('P8_TEST_CLUSTER_DIR')
    if not raw or not directory: pytest.skip('P8-owned disposable PostgreSQL not configured')
    url = make_url(raw); data = Path(directory).resolve()
    assert data.parent.parent == Path('/tmp') and data.parent.name.startswith('codex-P8-') and data.name == 'data'
    assert url.host == '127.0.0.1' and url.port != 5432 and url.database == 'slimteam_p8' and url.username == 'p8_validator'
    engine = create_engine(url)
    with engine.connect() as db: assert Path(db.scalar(text('SHOW data_directory'))).resolve() == data
    yield engine
    engine.dispose()


def user(tenant='p8_synthetic'):
    return {'id':'p8-validator', 'tenant_id':tenant, 'roles':['admin'], 'demo':False}


def test_migration_check_and_jsonb(engine):
    config = Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.check(config)
        for table, field in [('ai_tables','acl'), ('ai_table_rows','cells'), ('ai_cell_runs','snapshot')]:
            assert connection.scalar(text('SELECT data_type FROM information_schema.columns WHERE table_name=:t AND column_name=:c'), {'t':table,'c':field}) == 'jsonb'


def test_real_checklist_on_dump_copy_cost_preview_apply(engine):
    path = Path('/home/vishnia/Foodautoteam-wt/fixtures/PnL_SlimTeam_cheklist 3.xlsx')
    preview = files.preview(path.read_bytes(), path.name, 'Себестоимость SKU')
    assert preview['row_count'] == 98
    with Session(engine) as db:
        sku = db.scalar(select(SKU).where(SKU.code == '1205011105'))
        assert sku is not None, 'The dump must contain real checklist products'
        person = user(sku.tenant_id)
        obj = files.apply(db, person, s.ImportApply(name='P8: реальный чек-лист', **{k:preview[k] for k in ('preview','preview_hash')}))
        costs.bind(db, person, obj, s.CostBinding(version=obj.version, columns={k:k for k in ('sku','purchase','delivery','packaging','confirmed')}))
        empty = costs.preview(db, person, obj, date(2026,11,14))
        assert not empty['items'] and len(empty['skipped']) == 98
        assert len(empty['proposals']) == 98 and not any(p['confirmed'] for p in empty['proposals'])
        row = db.scalar(select(AITableRow).where(AITableRow.table_id == obj.id).order_by(AITableRow.position))
        tables.patch_cells(db, person, obj, [s.CellEdit(row_id=row.id, key='confirmed', value=True, version=row.version)])
        # Use a distinct price in the isolated copy so publication is exercised even
        # if the current catalog already contains the owner's first-row total.
        tables.patch_cells(db, person, obj, [s.CellEdit(row_id=row.id, key='purchase', value=row.cells['purchase'] + 1, version=row.version)])
        report = costs.preview(db, person, obj, date(2026,11,14))
        assert report['items'][0]['code'] == sku.code and report['items'][0]['state'] in ('new','changed')
        body = s.CostApply(effective_on=date(2026,11,14), fingerprint=report['fingerprint'], request_key=uuid4(), codes=[sku.code])
        result = costs.apply(db, person, obj, body)
        assert result['applied'] == 1
        assert costs.apply(db, person, obj, body)['unchanged'] is True
        from apps.api.services.product_cost_history import DatedCosts
        assert DatedCosts(db, person['tenant_id'], [sku.id]).value(sku,date(2026,11,14)) == Decimal('424.01')
        db.commit()
        assert db.scalar(select(Audit.id).where(Audit.action == 'calculation.unit_costs_applied'))


def test_real_http_filter_10000_rows_under_300ms(engine):
    from apps.api.main import app
    from apps.api.security import actor
    from apps.api.services.request_limits import RequestLimiter, config_from_env
    from apps.api.services.request_metrics import RequestMetrics
    with Session(engine) as db:
        person = user(); obj = tables.create(db, person, s.TableCreate(name='P8: 10000 строк'))
        from apps.api.ai_table_models import AITableColumn
        db.add(AITableColumn(tenant_id=obj.tenant_id, table_id=obj.id, key='n', title='Число', type='number', config={}))
        db.flush(); identity = obj.id
        db.execute(AITableRow.__table__.insert(), [{'id':str(uuid4()), 'tenant_id':obj.tenant_id, 'table_id':obj.id,
            'cells':{'n':str(i)}, 'position':i, 'created_by':person['id'], 'updated_by':person['id'], 'version':1} for i in range(10000)])
        tables.changed(db, person, obj, kind='performance_fixture'); db.commit()
    previous_engine = getattr(app.state, 'engine', None)
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    app.dependency_overrides[actor] = user
    try:
        client = TestClient(app)  # No lifespan: engine has already been verified above.
        # Warm the application's lazy route/middleware construction, as the
        # login and /me requests do before a real user opens their table.
        assert client.get('/health').status_code == 200
        params = {'filters':json.dumps([{'key':'n','op':'gte','value':'9000'}]), 'sorts':json.dumps([{'key':'n','direction':'desc'}]), 'limit':500}
        started = time.perf_counter()
        response = client.get('/v3/tables/' + identity + '/rows', params=params)
        elapsed = (time.perf_counter() - started) * 1000
        assert response.status_code == 200, response.text
        assert len(response.json()['items']) == 500 and response.json()['items'][0]['cells']['n'] == '9999'
        print(f'P8 real HTTP 10000 rows, numeric filter+sort, 500 returned: {elapsed:.2f} ms', flush=True)
        assert elapsed < 300
    finally:
        app.dependency_overrides.pop(actor)
        app.state.engine = previous_engine


def test_concurrent_versions_have_one_winner_and_atomic_history(engine):
    with Session(engine) as db:
        person = user(); obj = tables.create(db, person, s.TableCreate(name='P8: CAS'))
        from apps.api.ai_table_models import AITableColumn
        db.add(AITableColumn(tenant_id=obj.tenant_id, table_id=obj.id, key='name', title='Название', type='text', config={}))
        db.flush()
        row = tables.add_rows(db, person, obj, [s.RowCreate(cells={'name':'До'})])[0]
        identity, row_id = obj.id, row.id; db.commit()
    barrier = Barrier(2)
    def edit(value):
        with Session(engine) as db:
            barrier.wait(timeout=10)
            try:
                obj = tables.table(db, user(), identity, True, True)
                tables.patch_cells(db, user(), obj, [s.CellEdit(row_id=row_id, key='name', value=value, version=1)])
                db.commit(); return 200
            except HTTPException as error:
                db.rollback(); return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(edit,['Первый','Второй']))
    assert sorted(results) == [200,409]
    with Session(engine) as db:
        assert db.get(AITableRow,row_id).version == 2
        assert len(list(db.scalars(select(AITableCellHistory).where(AITableCellHistory.row_id == row_id, AITableCellHistory.column_key != '__row__')))) == 2
        obj = tables.table(db,user(),identity,True,True)
        tables.patch_cells(db,user(),obj,[s.CellEdit(row_id=row_id,key='name',value='Откат',version=2)])
        db.rollback()
        assert db.get(AITableRow,row_id).version == 2
