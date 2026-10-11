"""Owned ephemeral loopback API benchmark. Never targets an existing database."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed,TimeoutError as FuturesTimeout
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import json
import math
import os
from pathlib import Path
import platform
import re
import socket
import shutil
import sysconfig
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
ROUTES={'tasks_page':'/tasks-page?limit=25','catalog_page':'/catalog-page?limit=25','role_dashboard':'/role-dashboard'}
ROLES=('head','admin','product_manager','designer','buyer','logistician','finance','analyst','marketplace_manager','viewer')
DEFAULT_LIMITS={'enabled':True,'authenticated_requests':600,'public_requests':1200,'login_requests':30,'health_requests':120,'window_seconds':60}


def loopback_endpoint(value):
    try:
        url=urlsplit(value);port=url.port
    except ValueError:raise ValueError('Invalid owned loopback endpoint') from None
    if url.scheme!='http' or url.hostname not in {'127.0.0.1','::1'} or url.username or url.password or url.query or url.fragment or url.path not in {'','/'} or port is None or not 1024<=port<=65535:
        raise ValueError('Only an explicit HTTP literal-loopback host and unprivileged port are allowed')
    return url.hostname,port


def percentile(values,percentage):
    if not values:return None
    if not 0<=percentage<=100 or any(not math.isfinite(value) or value<0 for value in values):raise ValueError('Invalid latency samples')
    ordered=sorted(values);position=(len(ordered)-1)*percentage/100;lower=math.floor(position);upper=math.ceil(position)
    return round(ordered[lower]+(ordered[upper]-ordered[lower])*(position-lower),3)


def summary(samples):
    statuses={}
    for status,_ in samples:statuses[str(status)]=statuses.get(str(status),0)+1
    return {'count':len(samples),'status_counts':statuses,'failed':any(status!=200 for status,_ in samples),'p50_ms':percentile([elapsed for _,elapsed in samples],50),'p95_ms':percentile([elapsed for _,elapsed in samples],95),'percentile_method':'linear_interpolation_all_attempts_including_errors'}


def seed_fixture(path,scale):
    if scale not in {1000,10000} or path.exists():raise ValueError('A new synthetic fixture with scale 1000 or 10000 is required')
    # Import registers all application models; no lifespan or existing engine starts.
    import apps.api.main  # noqa: F401
    from sqlalchemy import create_engine,insert
    from sqlalchemy.orm import Session
    from apps.api.database import migrate
    from apps.api.models import SKU,Task
    engine=create_engine('sqlite:///'+path.resolve().as_posix());at=datetime(2026,1,1,tzinfo=timezone.utc)
    try:
        migrate(engine)
        with Session(engine) as db:
            for offset in range(0,scale,1000):
                indices=range(offset,min(offset+1000,scale))
                db.execute(insert(SKU),[{'id':f'benchmark-sku-{i:05d}','tenant_id':'demo','created_at':at+timedelta(seconds=i),'updated_at':at,'code':f'BENCH-{i:05d}','name':f'Синтетический товар {i:05d}','category':'benchmark','brand':'Synthetic','price':Decimal('100.00'),'cost':Decimal('30.00'),'stock':i%100,'channels':['WB'],'status':'active','version':1} for i in indices])
                db.execute(insert(Task),[{'id':f'benchmark-task-{i:05d}','tenant_id':'demo','created_at':at+timedelta(seconds=i),'updated_at':at,'title':f'Синтетическая задача {i:05d}','role':ROLES[i%len(ROLES)],'status':('open','in_progress','waiting','done')[i%4],'source':'manual','priority':'normal','due_at':at+timedelta(days=i%30),'version':1} for i in indices])
            db.commit()
    finally:engine.dispose()
    return {'tasks':scale,'catalog':scale,'tenant':'synthetic_demo','timestamp_basis':'2026-01-01T00:00:00Z','generator':'deterministic_v1'}


def create_benchmark_app():
    """Uvicorn factory refuses a non-fixture DATABASE_URL before importing main."""
    run_id=os.environ.get('BENCHMARK_RUN_ID','');raw=os.environ.get('BENCHMARK_FIXTURE','');path=Path(raw).resolve()
    if not re.fullmatch('[0-9a-f]{32}',run_id) or path.name!='benchmark.sqlite' or not path.parent.name.startswith('slimteam-benchmark-'+run_id+'-') or not path.is_file() or os.environ.get('DATABASE_URL')!='sqlite:///'+path.as_posix():raise RuntimeError('Owned benchmark fixture configuration required')
    from apps.api.main import app
    @app.middleware('http')
    async def owned_response(request,call_next):
        response=await call_next(request);response.headers['X-Benchmark-Run']=run_id;return response
    return app


def stop_owned_process(process):
    if process.poll() is not None:return
    process.terminate()
    try:process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill();process.wait(timeout=5)


def new_endpoint():
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as reserved:
        reserved.bind(('127.0.0.1',0));port=reserved.getsockname()[1]
    return 'http://127.0.0.1:'+str(port)


def server_environment(path,run_id):
    env={key:value for key,value in os.environ.items() if key in {'PATH','SystemRoot','SYSTEMROOT','WINDIR','TEMP','TMP','HOME','LANG','LC_ALL'}}
    env.update({'DATABASE_URL':'sqlite:///'+path.resolve().as_posix(),'BENCHMARK_FIXTURE':str(path.resolve()),'BENCHMARK_RUN_ID':run_id,'DEMO_MODE':'true','DEMO_EXTENDED_DATA':'false','WEB_ORIGIN':'http://127.0.0.1:3000','COOKIE_SECURE':'false','PYTHONPATH':os.pathsep.join(dict.fromkeys([str(ROOT),sysconfig.get_path('purelib'),sysconfig.get_path('platlib')])),'REQUEST_LIMITS_ENABLED':'true'})
    return env


def server_python():
    # Windows venv python.exe is a launcher: its PID can exit before its child.
    # Start the actual interpreter, adding only our own venv libraries explicitly.
    return str(getattr(sys,'_base_executable',sys.executable)) if os.name=='nt' else sys.executable


def cleanup_fixture(directory):
    # Only the directory created by this run; no process enumeration or live DB.
    path=Path(directory).resolve()
    if path.parent!=Path(tempfile.gettempdir()).resolve() or not re.fullmatch(r'slimteam-benchmark-[0-9a-f]{32}-.+',path.name):
        raise RuntimeError('Unowned benchmark cleanup target')
    for attempt in range(6):
        try:
            shutil.rmtree(path)
            return {'status':'complete'}
        except PermissionError:
            if attempt==5:raise
            time.sleep(.2)


@contextmanager
def owned_server(path,endpoint,run_id):
    host,port=loopback_endpoint(endpoint)
    process=subprocess.Popen([server_python(),'-m','uvicorn','scripts.benchmark_api:create_benchmark_app','--factory','--host',host,'--port',str(port),'--no-access-log','--no-proxy-headers','--log-level','warning'],cwd=ROOT,env=server_environment(path,run_id),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    try:yield process
    finally:stop_owned_process(process)


def wait_ready(client,process,run_id,deadline):
    while time.monotonic()<deadline:
        if process.poll() is not None:raise RuntimeError('Owned benchmark server exited')
        try:
            response=client.get('/health',timeout=min(1,max(.01,deadline-time.monotonic())))
            if response.status_code==200 and response.headers.get('X-Benchmark-Run')==run_id:return
        except Exception:pass
        time.sleep(.1)
    raise TimeoutError('Owned benchmark server readiness timeout')


def measure(client,path,iterations,concurrency,deadline,run_id):
    def request():
        started=time.perf_counter()
        try:
            response=client.get(path,timeout=min(5,max(.01,deadline-time.monotonic())))
            status=response.status_code if response.headers.get('X-Benchmark-Run')==run_id else 'unowned_response'
        except Exception:status='transport_error'
        return status,(time.perf_counter()-started)*1000
    samples=[]
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures=[pool.submit(request) for _ in range(iterations)]
        try:
            for future in as_completed(futures,timeout=max(.01,deadline-time.monotonic())):samples.append(future.result())
        except FuturesTimeout:
            for future in futures:future.cancel()
    result=summary(samples);result['requested_count']=iterations;result['incomplete']=len(samples)!=iterations;result['failed']=result['failed'] or result['incomplete']
    return result


def run(scale=1000,iterations=20,concurrency=1,warmup=2,role='head',duration_limit=180,endpoint=None):
    if scale not in {1000,10000} or type(iterations) is not int or not 1<=iterations<=100 or type(concurrency) is not int or not 1<=concurrency<=4 or type(warmup) is not int or not 0<=warmup<=5 or role not in ROLES or not 30<=duration_limit<=600:raise ValueError('Unsupported bounded benchmark options')
    import httpx
    endpoint=endpoint or new_endpoint();loopback_endpoint(endpoint);deadline=time.monotonic()+duration_limit;run_id=uuid4().hex
    directory=tempfile.mkdtemp(prefix='slimteam-benchmark-'+run_id+'-')
    results={};fixture=None;failure=None;cleanup={'status':'pending'};stage='seed_fixture'
    try:
        path=Path(directory)/'benchmark.sqlite';fixture=seed_fixture(path,scale)
        stage='server_start'
        with owned_server(path,endpoint,run_id) as process,httpx.Client(base_url=endpoint,trust_env=False,follow_redirects=False,timeout=5) as client:
            wait_ready(client,process,run_id,min(deadline,time.monotonic()+60))
            stage='synthetic_authentication'
            login=client.post('/auth/demo',json={'role':role},headers={'Origin':'http://127.0.0.1:3000'})
            if login.status_code!=200 or login.headers.get('X-Benchmark-Run')!=run_id:raise RuntimeError('Synthetic authentication failed')
            # Never serialize the cookie jar, token, response body, path IDs or logs.
            for name,route in ROUTES.items():
                stage='measure_'+name
                warmups=measure(client,route,warmup,1,deadline,run_id) if warmup else summary([])
                measured=measure(client,route,iterations,concurrency,deadline,run_id)
                measured['warmup_status_counts']=warmups['status_counts'];measured['warmup_failed']=warmups['failed'];results[name]=measured
                if time.monotonic()>=deadline:break
            stage='server_stop'
    except Exception as error:
        failure={'stage':stage,'error_type':type(error).__name__}
    finally:
        try:cleanup=cleanup_fixture(directory)
        except Exception as error:cleanup={'status':'failed','error_type':type(error).__name__,'owned_fixture_retained':True}
    failed=failure is not None or cleanup['status']!='complete' or len(results)!=len(ROUTES) or any(row['failed'] or row['warmup_failed'] for row in results.values())
    return {'status':'failed' if failed else 'complete','failure':failure,'cleanup':cleanup,'scope':'owned_loopback_ephemeral_sqlite','production_evidence':False,'ui_render_measured':False,'fixture':fixture,'role':role,'iterations_per_endpoint':iterations,'concurrency':concurrency,'warmup_per_endpoint':warmup,'duration_limit_seconds':duration_limit,'http_results':results,'limits':DEFAULT_LIMITS,'runtime':{'python':platform.python_version(),'os':platform.system(),'hardware':'not_recorded'},'limitations':['HTTP response latency only; no UI paint, browser, network infrastructure or production load evidence.','Synthetic SQLite fixture and one API process; not PostgreSQL or multi-instance scaling.','Limits stay enabled at default settings; 429 and other failures are reported, not discarded.']}



def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--scale',type=int,choices=[1000,10000],default=1000);parser.add_argument('--iterations',type=int,default=20);parser.add_argument('--concurrency',type=int,default=1);parser.add_argument('--warmup',type=int,default=2);parser.add_argument('--role',choices=ROLES,default='head');parser.add_argument('--duration-limit',type=int,default=180);parser.add_argument('--endpoint',help='Bind a NEW owned server to this literal loopback URL; never attach to an existing server');parser.add_argument('--output',type=Path)
    args=parser.parse_args(argv)
    try:result=run(args.scale,args.iterations,args.concurrency,args.warmup,args.role,args.duration_limit,args.endpoint)
    except Exception as error:result={'status':'failed','failure_stage':'setup_or_run','error_type':type(error).__name__,'details':'Suppressed: no request payload, cookie, token or database path is logged','production_evidence':False}
    encoded=json.dumps(result,ensure_ascii=False,indent=2)
    if args.output:
        with args.output.open('x',encoding='utf-8') as output:output.write(encoded+'\n')
    else:print(encoded)
    return 0 if result['status']=='complete' else 1


if __name__=='__main__':raise SystemExit(main())
