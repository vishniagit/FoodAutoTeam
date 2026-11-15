"""Constraint upgrade/downgrade on a disposable SQLite database, never the stand."""
import importlib
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa


def test_chart_view_roundtrip_preserves_existing_content(tmp_path):
    migration = importlib.import_module('apps.api.migrations.versions.d19c6a4e2b01_ai_table_chart_view')
    engine = sa.create_engine('sqlite:///' + str(tmp_path / 'charts-migration.db'))
    metadata = sa.MetaData()
    views = sa.Table('ai_table_views', metadata, sa.Column('id', sa.String(), primary_key=True),
                     sa.Column('kind', sa.String(), nullable=False), sa.Column('filters', sa.JSON(), nullable=False),
                     sa.CheckConstraint("kind IN ('grid','kanban','gallery')", name='ck_ai_view_kind'))
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(views.insert(), {'id': 'existing', 'kind': 'grid', 'filters': [{'key': 'n', 'value': 2}]})
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        connection.execute(views.insert(), {'id': 'chart', 'kind': 'chart', 'filters': []})
        assert connection.scalar(sa.select(views.c.kind).where(views.c.id == 'chart')) == 'chart'
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert list(connection.execute(sa.select(views).order_by(views.c.id))) == [
            ('chart', 'grid', []), ('existing', 'grid', [{'key': 'n', 'value': 2}])]
        with pytest.raises(sa.exc.IntegrityError):
            connection.execute(views.insert(), {'id': 'unsupported', 'kind': 'chart', 'filters': []})
    engine.dispose()
