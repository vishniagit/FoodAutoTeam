"""P16 browser fixture: a migrated disposable SQLite database and copied login
hashes read from the stand. No marketplace/Telegram/Codex executors run here.
"""
import os
from pathlib import Path
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from tests.platform_autopilot_browser_fixture import stand_environment


def create_app():
    from apps.api.main import app, seed
    from apps.api.database import migrate
    from apps.api.domains.approvals import ensure_workspace
    from apps.api.local_account_models import LocalAccount
    from apps.api.workspace_models import Employee, Review
    from apps.api.models import SKU
    target=Path(os.environ['P16_BROWSER_DATABASE'])
    assert str(target).startswith('/tmp/codex-P16-')
    os.environ.update(DATABASE_URL='sqlite:///'+str(target),DEMO_MODE='false',PLATFORM_MODE='true',AUTO_MIGRATE='false',TELEGRAM_REPORT_MENU_ENABLED='false',AUTOPILOT_LIVE_WRITES='false',AUTOPILOT_LIVE_KINDS='')
    engine=create_engine(os.environ['DATABASE_URL'])
    migrate(engine)
    stand=create_engine(stand_environment()['DATABASE_URL'],hide_parameters=True)
    with stand.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        with Session(bind=connection) as source,Session(engine) as db:
            seed(db);ensure_workspace(db,'demo')
            for account in source.scalars(select(LocalAccount).where(LocalAccount.login.in_(['stand-head','stand-manager','stand-designer']))):
                values={column.name:getattr(account,column.name) for column in LocalAccount.__table__.columns}
                values['tenant_id']='demo';db.add(LocalAccount(**values))
                db.add(Employee(tenant_id='demo',subject='local:'+account.id,name=account.login,roles=account.roles,active=True))
            sku=db.scalar(select(SKU.id).where(SKU.tenant_id=='demo'))
            for rating in (2,4):db.add(Review(tenant_id='demo',source_id=f'p16-browser-{rating}',sku_id=sku,channel='wb',text='Проверочный отзыв',rating=rating,status='new',safety_flag=False))
            db.commit()
    stand.dispose();engine.dispose()
    # Prevent accidental connector execution in all HTTP requests; allow only
    # this machine's database and browser traffic.
    import socket
    original=socket.socket.connect
    def local_only(sock,address):
        if isinstance(address,tuple) and address[0] not in ('127.0.0.1','127.0.0.2','localhost','::1'):
            raise AssertionError('P16 blocks external transport')
        return original(sock,address)
    socket.socket.connect=local_only
    return app
