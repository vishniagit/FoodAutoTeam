"""The combined wave has one real head and no metadata exclusions."""
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from apps.api.main import app  # noqa: F401 -- register every model
from apps.api.models import Base


@pytest.fixture(params=["sqlite", "postgresql"])
def merge_engine(request, tmp_path):
    if request.param == "sqlite":
        engine = create_engine("sqlite:///" + str(tmp_path / "merge.db"))
        try:
            yield engine
        finally:
            engine.dispose()
        return
    value = os.getenv("W4_TEST_DATABASE_URL")
    if not value:
        pytest.skip("W4-owned PostgreSQL is not configured")
    url = make_url(value)
    assert url.database == "codex_f4_w4" and str(url.query.get("host", "")).startswith("/tmp/codex-W4-")
    admin = create_engine(url)
    schema = "w4_merge_" + uuid4().hex
    with admin.begin() as db:
        db.execute(text("CREATE SCHEMA " + schema))
    engine = create_engine(url, connect_args={"options": "-csearch_path=" + schema})
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as db:
            db.execute(text("DROP SCHEMA " + schema + " CASCADE"))
        admin.dispose()


def test_w4_unfiltered_metadata_and_roundtrip(merge_engine):
    config = Config("alembic.ini")
    scripts = ScriptDirectory.from_config(config)
    heads = scripts.get_heads()
    assert len(heads) == 1
    assert "f5a6b7c8d9e0" in {rev.revision for rev in scripts.iterate_revisions(heads[0], "base")}
    assert set(scripts.get_revision("f5a6b7c8d9e0").down_revision) == {
        "f1b1526a1121", "f3d5e7a9b1c2", "f4a1b2c3d4e5",
    }
    with merge_engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "f3c4d5e6a7b8")
        connection.execute(text("INSERT INTO skus (id,tenant_id,code,name,category,stock,price,cost,channels,created_at,updated_at) VALUES ('w4','w4','W4','Сохранённый товар','Еда',7,10.01,5.02,'[]',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
        connection.commit()
        for roundtrip in range(2):
            command.upgrade(config, "head")
            connection.commit()
            command.check(config)
            assert compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}), Base.metadata) == []
            assert connection.execute(text("SELECT stock,is_component FROM skus WHERE id='w4'")).one() == (7, 0)
            connection.commit()
            if roundtrip == 0:
                command.downgrade(config, "f3c4d5e6a7b8")
                connection.commit()
                assert connection.scalar(text("SELECT stock FROM skus WHERE id='w4'")) == 7
                connection.commit()
