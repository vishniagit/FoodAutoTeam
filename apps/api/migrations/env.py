import os
from alembic import context
from sqlalchemy import engine_from_config, pool
from apps.api.models import Base
from apps.api import model_registry  # noqa: F401 -- register all persisted tables

config = context.config
target_metadata = Base.metadata

def run(connection):
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=connection.dialect.name == 'sqlite', compare_type=True)
    with context.begin_transaction():
        context.run_migrations()

if context.is_offline_mode():
    context.configure(url=os.getenv('DATABASE_URL',config.get_main_option('sqlalchemy.url')),target_metadata=target_metadata,literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
elif config.attributes.get('connection') is not None:
    run(config.attributes['connection'])
else:
    section = config.get_section(config.config_ini_section)
    section['sqlalchemy.url'] = os.getenv('DATABASE_URL',section['sqlalchemy.url'])
    engine = engine_from_config(section,prefix='sqlalchemy.',poolclass=pool.NullPool)
    with engine.connect() as connection:
        run(connection)
