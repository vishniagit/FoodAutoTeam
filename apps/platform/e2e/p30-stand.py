import json, os, secrets, socket, subprocess, sys, base64, io
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
WORK=Path('/tmp/codex-P30-work')
os.environ.update(TMPDIR=str(WORK),PYTHONDONTWRITEBYTECODE='1',DEMO_MODE='false',PLATFORM_MODE='true',AUTO_MIGRATE='false',AUTOPILOT_LIVE_WRITES='false',AUTOPILOT_LIVE_KINDS='',MP_CATALOG_SYNC_ENABLED='false',TELEGRAM_REPORT_MENU_ENABLED='false',COOKIE_SECURE='false',WEB_ORIGIN='http://127.0.0.1:13166',PACKAGING_CODEX_DIR=str(WORK/'no-codex'),PACKAGING_CODEX_TMPDIR=str(WORK/'codex'))
connect=socket.socket.connect
def local(self,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1'):raise AssertionError('External socket forbidden')
    return connect(self,address)
socket.socket.connect=local
BINARY=ROOT/'.tools/postgresql/runtime/usr/lib/postgresql/18/bin'
os.environ['LD_LIBRARY_PATH']=str(ROOT/'.tools/postgresql/runtime/usr/lib/x86_64-linux-gnu')
def pg(name,*args):
    with (WORK/(name+'.log')).open('a') as output:subprocess.run([str(BINARY/name),*map(str,args)],env=os.environ,stdout=output,stderr=subprocess.STDOUT,check=True)
if '--prepare' in sys.argv:
    assert not (WORK/'pg').exists()
    password=secrets.token_urlsafe(32);p=WORK/'pg-password';p.write_text(password);p.chmod(0o600)
    pg('initdb','-D',WORK/'pg','-U','codex_p30','--pwfile',p,'--auth-host=scram-sha-256','--auth-local=scram-sha-256','--no-locale','--encoding=UTF8','-L',ROOT/'.tools/postgresql/runtime/usr/share/postgresql/18');p.unlink()
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    pg('pg_ctl','-D',WORK/'pg','-l',WORK/'pg.log','-o',f"-h 127.0.0.1 -p {port} -k '' -c shared_buffers=16MB -c max_connections=20 -c max_locks_per_transaction=1024 -c jit=off",'-w','start')
    os.environ['PGPASSWORD']=password;pg('createdb','-h','127.0.0.1','-p',port,'-U','codex_p30','codex_p30')
    runtime={'url':f'postgresql+psycopg://codex_p30:{password}@127.0.0.1:{port}/codex_p30','port':port};p=WORK/'runtime.json';p.write_text(json.dumps(runtime));p.chmod(0o600)
    os.environ['DATABASE_URL']=runtime['url']
    from apps.api.main import app
    from apps.api.database import migrate
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from apps.api.models import SKU
    from apps.api.local_account_models import LocalAccount
    from apps.api.workspace_models import Employee
    from apps.api.services.local_auth import hash_password
    from apps.api.domains.design import AssetInput,asset_create
    from PIL import Image,ImageDraw
    engine=create_engine(runtime['url'],hide_parameters=True);migrate(engine)
    fixture={'sku':'p30-product','tenant':'codex-P30','accounts':{}}
    with Session(engine) as db:
        db.add(SKU(id=fixture['sku'],tenant_id=fixture['tenant'],code='P30-PHOTO',name='Гранола с орехами · проверка PhotoCraft',brand='SlimTeam',category='Продукты питания',stock=0,price=100,cost=30,status='active'))
        for role,roles in [('head',['head']),('designer',['designer']),('manager',['marketplace_manager'])]:
            password=secrets.token_urlsafe(24);row=LocalAccount(tenant_id=fixture['tenant'],login='p30-'+role,password_hash=hash_password(password),roles=roles,active=True);db.add(row);db.flush()
            db.add(Employee(tenant_id=fixture['tenant'],name='Проверка P30 · '+role,subject='local:'+row.id,roles=roles,active=True))
            fixture['accounts'][role]={'login':row.login,'password':password}
        db.commit()
        image=Image.new('RGB',(800,1000),'#e7eee5');draw=ImageDraw.Draw(image);draw.rounded_rectangle((200,200,600,800),radius=40,fill='#c3a16c');draw.rectangle((230,350,570,650),fill='#f7f2dd');draw.text((305,440),'SLIMTEAM',fill='#264736',font_size=34);draw.text((310,500),'GRANOLA',fill='#264736',font_size=30)
        output=io.BytesIO();image.save(output,'PNG');data='data:image/png;base64,'+base64.b64encode(output.getvalue()).decode();(WORK/'source.png').write_bytes(output.getvalue())
        user={'id':'fixture','tenant_id':fixture['tenant'],'roles':['designer'],'demo':False}
        for i in range(10):
            row=asset_create(AssetInput(sku_id=fixture['sku'],name='Исходное фото' if i==9 else f'Фото {i+1}',rights='Синтетическое изображение для приёмки P30',png=data),user,db)
            fixture['asset']=row['id']
    fixture['png']=data;p=WORK/'fixture.json';p.write_text(json.dumps(fixture));p.chmod(0o600)
    from alembic.config import Config
    from alembic import command
    with engine.connect() as connection:
        connection.exec_driver_sql('SET TRANSACTION READ ONLY');cfg=Config(str(ROOT/'alembic.ini'));cfg.attributes['connection']=connection
        try:command.check(cfg);result='passed'
        except Exception as error:result=type(error).__name__+': '+str(error)
        (WORK/'alembic-own.txt').write_text(result);connection.rollback()
    engine.dispose();print('Owned P30 PostgreSQL prepared with 3 roles, 1 product and 10 synthetic photos',flush=True)
elif '--serve' in sys.argv:
    runtime=json.loads((WORK/'runtime.json').read_text())
    try:
        with socket.create_connection(('127.0.0.1',runtime['port']),timeout=1):pass
    except OSError:
        # The tool runner terminates preparation's child processes on exit.
        (WORK/'pg/postmaster.pid').unlink(missing_ok=True)
        pg('pg_ctl','-D',WORK/'pg','-l',WORK/'pg.log','-o',f"-h 127.0.0.1 -p {runtime['port']} -k '' -c shared_buffers=16MB -c max_connections=20 -c max_locks_per_transaction=1024 -c jit=off",'-w','start')
    os.environ.update(DATABASE_URL=runtime['url'],PLATFORM_DIST=str(WORK/'dist'))
    import uvicorn, threading,time
    server=uvicorn.Server(uvicorn.Config('apps.api.platform_main:app',host='127.0.0.1',port=13167,access_log=False,timeout_graceful_shutdown=3))
    def stop():
        while not (WORK/'stop-api').exists():time.sleep(.2)
        server.should_exit=True
    threading.Thread(target=stop,daemon=True).start()
    try:server.run()
    finally:pg('pg_ctl','-D',WORK/'pg','-m','fast','-w','stop')
elif '--stop' in sys.argv:pg('pg_ctl','-D',WORK/'pg','-m','fast','-w','stop')
