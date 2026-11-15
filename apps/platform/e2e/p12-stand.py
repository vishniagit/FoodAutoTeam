"""P12 acceptance on the local stand; no production URLs or external sockets."""
import json
import os
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = value.strip().strip('"').strip("'")
from sqlalchemy.engine import make_url
url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand'), 'Stand database required'
bind_host=os.environ.get('P12_BIND_HOST','127.0.0.1')
assert bind_host in ('127.0.0.1','127.0.0.2')
os.environ.update(AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AUTO_MIGRATE='false',
                  DEMO_MODE='false', WEB_ORIGIN=f'http://{bind_host}:13118', COOKIE_SECURE='false')
connect = socket.socket.connect

def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '127.0.0.2', '::1'):
        raise AssertionError('External network forbidden in P12 acceptance')
    return connect(self, address)
socket.socket.connect = local

if sys.argv[1] == '--serve':
    import uvicorn
    uvicorn.run('apps.api.main:app', host=bind_host, port=13119, access_log=False, timeout_graceful_shutdown=3)
elif sys.argv[1] == '--alembic-check':
    from sqlalchemy import create_engine, text
    from alembic import command
    from alembic.config import Config
    engine = create_engine(url)
    with engine.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        config = Config(str(ROOT/'alembic.ini'))
        config.attributes['connection'] = connection
        command.check(config)
        connection.rollback()
    engine.dispose()
elif sys.argv[1] == '--reconcile':
    from fastapi.encoders import jsonable_encoder
    from sqlalchemy import create_engine, select, text
    from sqlalchemy.orm import Session
    from apps.api.main import app
    from apps.api.local_account_models import LocalAccount
    from apps.api.services.platform_snapshots import current_actor
    from apps.api.services import stock_v2, onec_stock
    from apps.api.domains.workspace_v2 import recommendations
    from apps.api.domains.platform_v3 import supply
    from apps.api.services.platform_ops_cache import clear
    engine=create_engine(url)
    with Session(engine) as db:
        db.execute(text('SET TRANSACTION READ ONLY'))
        account=db.scalar(select(LocalAccount).where(LocalAccount.login=='stand-head'))
        user=current_actor(db,'local:'+account.id,account.tenant_id)
        clear()
        old=recommendations(user,db)
        new=supply.replenishment(user,db)['data']
        fields=('id','stock','days_stock','quantity','supplier_id','estimate_quantity','units_30','reason')
        assert [{k:r[k] for k in fields} for r in new['items']]==[{k:r[k] for k in fields} for r in jsonable_encoder(old)['items']]
        legacy_stock=jsonable_encoder(stock_v2.overview(db,user))
        current_stock=supply.stock('all',user,db)['data']
        assert current_stock==legacy_stock
        warehouse=jsonable_encoder(onec_stock.overview(db,user['tenant_id']))
        assert supply.warehouse(user,db)['data']==warehouse
        report={'read_only':db.scalar(text('SHOW transaction_read_only')),'as_of':old['as_of'],
                'replenishment_equal':True,'replenishment_rows':len(new['items']), 'stock_equal':True,
                'stock_rows':len(current_stock['products']),'warehouse_equal':True,'warehouse_rows':len(warehouse['products']),
                'fields':fields, 'source_dates':current_stock['sources'],
                'warehouse_as_of':(warehouse['snapshot'] or {}).get('as_of')}
        Path(sys.argv[2]).write_text(json.dumps(jsonable_encoder(report),ensure_ascii=False,indent=2)+'\n')
        db.rollback()
    engine.dispose()
    print('Legacy supply / v3 reconciliation passed (read-only)')
