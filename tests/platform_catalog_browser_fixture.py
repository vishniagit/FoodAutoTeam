"""P15 isolated browser app: stand identities, local business data, no workers."""
from contextlib import asynccontextmanager
import os
from pathlib import Path
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from tests.platform_autopilot_browser_fixture import stand_environment


def create_app():
    from apps.api.main import app
    from apps.api.models import Base
    from apps.api.local_account_models import LocalAccount
    from apps.api.workspace_models import Employee
    from apps.api.services.request_limits import RequestLimiter, config_from_env
    from apps.api.services.request_metrics import RequestMetrics
    from tests.test_platform_api_core import populated
    target = Path(os.environ['P15_BROWSER_DATABASE'])
    assert target.is_relative_to('/tmp') and 'codex-P15-' in str(target)
    engine = create_engine('sqlite:///'+str(target), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    populated.__wrapped__(engine)
    stand = create_engine(stand_environment()['DATABASE_URL'])
    assert stand.url.database == 'slimteam_stand'
    with stand.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        with Session(bind=connection) as source, Session(engine) as destination:
            for account in source.scalars(select(LocalAccount).where(LocalAccount.login.in_(['stand-head', 'stand-manager', 'stand-designer']))):
                values = {column.name: getattr(account, column.name) for column in LocalAccount.__table__.columns}
                values['tenant_id'] = 'pa1'
                destination.add(LocalAccount(**values))
                destination.add(Employee(tenant_id='pa1', subject='local:'+account.id, name=account.login, roles=account.roles, active=True))
            destination.commit()
    stand.dispose()
    os.environ['MARKETPLACE_TENANT_ID'] = 'pa1'
    os.environ['AUTOPILOT_LIVE_WRITES'] = 'false'
    os.environ['AUTOPILOT_LIVE_KINDS'] = ''
    @asynccontextmanager
    async def lifespan(application):
        application.state.engine = engine
        application.state.request_limiter = RequestLimiter(config_from_env(os.environ))
        application.state.request_metrics = RequestMetrics()
        application.state.request_body_limit = 12*1024*1024
        application.state.document_upload_body_limit = 28*1024*1024
        try: yield
        finally: engine.dispose()
    app.router.lifespan_context = lifespan
    return app
