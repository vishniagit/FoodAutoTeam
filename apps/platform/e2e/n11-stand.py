"""N11 local-only acceptance. Stand is asserted before opening any connection."""
import json
import os
from pathlib import Path
import socket
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        k,v=line.split('=',1);os.environ[k]=v.strip().strip('"').strip("'")
from sqlalchemy import create_engine, select, text, func
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
url=make_url(os.environ['DATABASE_URL'])
assert (url.host,url.port,url.database)==('127.0.0.1',5441,'slimteam_stand')
os.environ.update(AUTO_MIGRATE='false',DEMO_MODE='false',PLATFORM_MODE='true',COOKIE_SECURE='false',
                  WEB_ORIGIN='http://127.0.0.1:13180',AUTOPILOT_LIVE_WRITES='false',AUTOPILOT_LIVE_KINDS='',
                  TELEGRAM_REPORT_MENU_ENABLED='false')
connect=socket.socket.connect

def local(self,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1'):
        raise AssertionError('N11 external connections forbidden')
    return connect(self,address)
socket.socket.connect=local
if sys.argv[1]=='--serve':
    import uvicorn
    server=uvicorn.Server(uvicorn.Config('apps.api.main:app',host='127.0.0.1',port=13181,access_log=False,timeout_graceful_shutdown=3))
    import threading, time
    marker=Path(os.environ['TMPDIR'])/'stop-api'
    assert str(marker).startswith('/tmp/codex-N11-')
    def stop_watch():
        while not marker.exists(): time.sleep(.2)
        server.should_exit=True
    threading.Thread(target=stop_watch,daemon=True).start()
    server.run()
elif sys.argv[1]=='--alembic-check':
    from alembic import command
    from alembic.config import Config
    engine=create_engine(url)
    with engine.connect() as conn:
        conn.execute(text('SET TRANSACTION READ ONLY'))
        config=Config(str(ROOT/'alembic.ini'));config.attributes['connection']=conn
        command.check(config);conn.rollback()
    engine.dispose()
elif sys.argv[1]=='--inventory':
    from apps.api.main import app
    from apps.api.models import Base
    from apps.api.local_account_models import LocalAccount
    from apps.api.services.platform_snapshots import current_actor
    from apps.api.services import platform_new_products as service
    engine=create_engine(url)
    with Session(engine) as db:
        db.execute(text('SET TRANSACTION READ ONLY'))
        names=['attachments','group_chat_files','group_chat_messages','discussion_messages','saved_discoveries','ideas','development_dossiers','discovery_searches','discovery_candidates','discovery_idea_links','supplier_samples','rfq_requests','supplier_quotes','food_specifications','sku_launch_requests','competition_watches','packaging_labels','suppliers','design_projects','design_assets','design_project_revisions','lifecycle_policies']
        inventory={}
        account=db.scalar(select(LocalAccount).where(LocalAccount.login=='stand-head'))
        user=current_actor(db,'local:'+account.id,account.tenant_id)
        for name in names:
            table=Base.metadata.tables[name]
            q=select(func.count()).select_from(table).where(table.c.tenant_id==user['tenant_id'])
            total=db.scalar(q)
            recent=db.scalar(q.where(table.c.created_at>=__import__('datetime').datetime.now(__import__('datetime').timezone.utc)-__import__('datetime').timedelta(days=60))) if 'created_at' in table.c else None
            inventory[name]={'total':total,'last_60_days':recent}
        from apps.api.workspace_models import DesignProject
        from apps.api.models import SKU
        pack=db.scalars(select(DesignProject).where(DesignProject.tenant_id==user['tenant_id'],DesignProject.brief.startswith('AI упаковка · запуск '))).all()
        selected_sku=db.get(SKU,pack[0].sku_id) if pack else db.scalar(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.status!='archived').order_by(SKU.code))
        package_inventory={'saved_packaging_variants':len(pack),'selected_sku_variants':sum(r.sku_id==selected_sku.id for r in pack) if selected_sku else 0,'sku':{k:getattr(selected_sku,k) for k in ('id','name','code')} if selected_sku else None}
        page=service.listing(db,user)
        assert page['total']==inventory['ideas']['total']+inventory['development_dossiers']['total']
        report={'transaction_read_only':db.scalar(text('SHOW transaction_read_only')),'inventory':inventory,'packaging':package_inventory,'projection_total':page['total'], 'research_categories':service.research(db,user)['assortments'],'pending':service.pending(db,user)}
        Path(sys.argv[2]).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
        db.rollback()
    engine.dispose()
    print('Stand inventory and facade reconciliation passed in read-only transaction')
