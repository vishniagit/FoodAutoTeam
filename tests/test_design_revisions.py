import re
from copy import deepcopy
from decimal import Decimal
import os
from types import SimpleNamespace
from uuid import uuid4
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,delete,event,select,text,update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Audit,Base,SKU,Task
from apps.api.calendar_models import BusinessCalendar
from apps.api.task_transition_models import TaskTransitionFact
from apps.api.workspace_models import BrandPreset,DesignAsset,DesignProject
from apps.api.design_revision_models import DesignRevisionBase,DesignProjectRevision as Revision
from apps.api.services import design_revisions as service

USER={'id':'designer','tenant_id':'one','roles':['head'],'demo':True}


def capture(engine,action='created'):
    with Session(engine) as db:
        row=db.get(DesignProject,'project');rev=service.capture_transition(db,row,USER,action);identity=rev.id;db.commit();return identity


def test_postgres_native_revision_chain_and_sql_guard():
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL is not configured')
    schema='design_revision_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        Base.metadata.create_all(engine,tables=[SKU.__table__,BrandPreset.__table__,DesignAsset.__table__,DesignProject.__table__]);DesignRevisionBase.metadata.create_all(engine,tables=[Revision.__table__])
        with Session(engine) as db:
            db.add(DesignProject(id='legacy',tenant_id='one',sku_id='missing',preset_id='missing',source_asset_id='missing',result_asset_id='missing',title='Legacy design',brief='',settings={},status='draft',version=7));db.flush()
            row=db.get(DesignProject,'legacy');baseline=service.capture_observed_current(db,row)
            row.version=8;row.status='review';revision=service.capture_transition(db,row,USER,'submitted');assert service.integrity(db,revision)=='verified'
            assert revision.previous_hash==baseline.chain_hash;db.commit()
        for statement in [update(Revision).values(action='edited'),delete(Revision)]:
            with pytest.raises(DBAPIError):
                with engine.begin() as conn:conn.execute(statement)
        with Session(engine) as db:
            row=db.scalar(select(Revision).where(Revision.project_version==8));assert service.integrity(db,row)=='verified'
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def test_postgres_concurrent_legacy_submit_has_one_transition():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from apps.api.domains.platform_v3.files_research import router
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL is not configured')
    schema='design_concurrent_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        models = (SKU, BrandPreset, DesignAsset, DesignProject, Revision, Task, Audit, BusinessCalendar, TaskTransitionFact)
        Base.metadata.create_all(engine, tables=[model.__table__ for model in models])
        with Session(engine) as db:
            db.add(DesignProject(id='legacy',tenant_id='one',sku_id='missing',preset_id='missing',source_asset_id='missing',result_asset_id='missing',title='Legacy design',brief='',settings={},status='draft',version=7));db.commit()
        app=FastAPI();app.state.engine=engine;app.include_router(router, prefix='/v3');app.dependency_overrides[security.actor]=lambda:USER
        barrier=Barrier(2)
        def submit():
            with TestClient(app) as client:
                barrier.wait(timeout=10);return client.patch('/v3/packaging/design/projects/legacy',json={'version':7,'action':'submit'}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(lambda _:submit(),range(2)))
        assert sorted(statuses)==[200,422]
        with Session(engine) as db:
            rows=db.scalars(select(Revision).order_by(Revision.project_version)).all()
            assert [row.project_version for row in rows]==[7,8]
            assert all(service.integrity(db,row)=='verified' for row in rows)
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def migration_template():
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec,spec_from_loader
    from pathlib import Path
    loader=SourceFileLoader('design_revision_migration_template',str(Path(__file__).resolve().parents[1]/'docs/migration-templates/design-revisions-v44.py.template'))
    module=module_from_spec(spec_from_loader(loader.name,loader));loader.exec_module(module);return module


def test_unmounted_template_empty_roundtrip_and_asset_guards():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine,tables=[DesignAsset.__table__])
    template=migration_template()
    with engine.begin() as conn:
        conn.execute(text('DROP TRIGGER design_asset_no_update'));conn.execute(text('DROP TRIGGER design_asset_no_delete'))
        template.op=Operations(MigrationContext.configure(conn));template.upgrade()
        conn.execute(DesignAsset.__table__.insert().values(id='asset',tenant_id='one',sku_id='sku',name='Image',kind='source',rights='Rights',data=b'PNG',width=100,height=100,sha256='a'*64,creator='actor'))
        with pytest.raises(DBAPIError):conn.execute(update(DesignAsset).values(name='Modified'))
        with pytest.raises(DBAPIError):conn.execute(delete(DesignAsset))
        template.downgrade()
        # Empty rollback drops only its guards, not existing asset records.
        conn.execute(update(DesignAsset).values(name='Allowed after downgrade'))
    engine.dispose()
