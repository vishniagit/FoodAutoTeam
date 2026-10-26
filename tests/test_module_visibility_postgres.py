from concurrent.futures import ThreadPoolExecutor
from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_postgres import postgres
from apps.api.domains.module_visibility import ModuleSettings, save_modules
from apps.api.models import Audit
from apps.api.module_visibility_models import ModuleVisibility


def test_concurrent_create_and_update_keep_one_version_and_audit(postgres):
    user = {'id': 'owner', 'roles': ['head'], 'tenant_id': 'one'}

    def save(version):
        with Session(postgres) as db:
            try:
                return save_modules(ModuleSettings(version=version, hidden_modules=['workspace:finance']), Response(), user, db).version
            except HTTPException as error:
                db.rollback()
                return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save, [0, 0])) == [1, 409]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save, [1, 1])) == [2, 409]
    with Session(postgres) as db:
        rows = db.scalars(select(ModuleVisibility)).all()
        assert len(rows) == 1 and rows[0].version == 2
        assert len(db.scalars(select(Audit).where(Audit.action == 'modules.visibility_updated')).all()) == 2
