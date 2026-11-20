"""Optional native CAS/dedup check, in a disposable schema of the stand only."""
from concurrent.futures import ThreadPoolExecutor
import os
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from apps.api.autopilot_models import AutopilotPolicy
from apps.api.autopilot_schemas import Settings
from apps.api.models import Audit, Base, SKU, now
from apps.api.workspace_models import ProductPolicy
from apps.api.mp_action_models import MPAction
from apps.api.services import platform_autopilot as service
from tests.test_platform_autopilot import proposal


def test_parallel_generation_creates_one_draft_and_one_audit(monkeypatch):
    raw = os.getenv('P13C_TEST_DATABASE_URL')
    if not raw:
        pytest.skip('P13C stand PostgreSQL not configured')
    url = make_url(raw)
    assert url.host in ('127.0.0.1', 'localhost') and url.database == 'slimteam_stand'
    schema = 'p13c_'+uuid4().hex
    admin = create_engine(url)
    with admin.begin() as db:
        db.execute(text(f'CREATE SCHEMA {schema}'))
    engine = create_engine(url, connect_args={'options': f'-csearch_path={schema}'})
    user = {'id': 'head', 'tenant_id': 'p13c', 'roles': ['head']}
    monkeypatch.setattr(service.autopilot_planning, 'proposals', lambda *args, **kwargs: ([proposal()], ''))
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add(SKU(id='sku', tenant_id='p13c', code='P13C', name='Товар', category='Тест',
                       stock=10, price=100, cost=40, status='active'))
            db.add(ProductPolicy(tenant_id='p13c', sku_id='sku', price_floor=50, price_ceiling=500,
                                 max_price_step_pct=20))
            rule = AutopilotPolicy(tenant_id='p13c', kind='price', provider='wb', mode='drafts',
                creator='head', actor_roles=['head'], observed_since=now(), settings=Settings().model_dump(mode='json'))
            db.add(rule)
            db.commit()
            identity, version = rule.id, rule.version
            preview = service.trial(db, user, rule)[0]
        barrier = Barrier(2)
        def generate(_):
            with Session(engine) as db:
                barrier.wait(timeout=10)
                row = service.get_rule(db, user, identity, version, lock=True)
                result = service.generate(db, user, row, preview_hash=preview['preview_hash'])
                db.commit()
                return len(result['items'])
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(generate, range(2))) == [0, 1]
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(MPAction)) == 1
            assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'mp_action.draft')) == 1
            assert db.scalar(select(MPAction.status)) == 'draft'
    finally:
        engine.dispose()
        with admin.begin() as db:
            db.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()
