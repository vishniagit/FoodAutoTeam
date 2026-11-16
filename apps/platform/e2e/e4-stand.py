"""E4 stand verification; hard bound to stand and read-only PostgreSQL."""
import json
import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = value.strip().strip('"').strip("'")
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand')
os.environ.update(AUTO_MIGRATE='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', TELEGRAM_REPORT_MENU_ENABLED='false')
connect = socket.socket.connect

def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('E4 external connections forbidden')
    return connect(self, address)

socket.socket.connect = local
from apps.api.main import app  # register models without running lifespan
from apps.api.local_account_models import LocalAccount
from apps.api.services.platform_snapshots import current_actor
from apps.api.services import platform_editor, platform_factory
from apps.api.domains.platform_v3.editor_schemas import ProjectPage, EditorProducts
from apps.api.domains.platform_v3.factory_schemas import FactoryQueue
engine = create_engine(url, connect_args={'options': '-c default_transaction_read_only=on'})
with engine.connect() as conn:
    assert conn.scalar(text('SHOW transaction_read_only')) == 'on'
    if sys.argv[1] == '--alembic-check':
        from alembic import command
        from alembic.config import Config
        config = Config(str(ROOT / 'alembic.ini'))
        config.attributes['connection'] = conn
        command.check(config)
    else:
        checks=[]
        with Session(bind=conn) as db:
            for role in ('head', 'manager', 'designer'):
                account=db.scalar(select(LocalAccount).where(LocalAccount.login=='stand-'+role))
                user=current_actor(db,'local:'+account.id,account.tenant_id)
                projects=ProjectPage.model_validate(platform_editor.projects(db,user))
                products=EditorProducts.model_validate(platform_editor.products_page(db,user,without_projects=True))
                queue=FactoryQueue.model_validate(platform_factory.queue(db,user,limit=100))
                checks.append(dict(role=role,projects=len(projects.items),products_without_projects=len(products.items),
                    queue_total=queue.total,queue_page=len(queue.items),stage_counts=queue.stage_counts,
                    provider_counts=queue.provider_counts,read_only=True))
        Path(sys.argv[2]).write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
        print('E4 real stand: three role contracts valid; PostgreSQL read-only enforced')
    conn.rollback()
engine.dispose()
