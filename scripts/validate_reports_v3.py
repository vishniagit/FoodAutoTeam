"""P9 rehearsal on an isolated PostgreSQL restored from a local dump.

Never connects to the source DB. Credentials, integration keys, user accounts
and live queues are not restored. Everything temporary is under /tmp/codex-P9-*.
"""
import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump',type=Path,required=True)
    parser.add_argument('--pg-bin',type=Path,required=True)
    parser.add_argument('--pg-share',type=Path,required=True)
    parser.add_argument('--library-path',type=Path,required=True)
    args=parser.parse_args(); root=Path(__file__).resolve().parents[1]
    archive=args.dump.resolve(); binary=args.pg_bin.resolve()
    if not archive.is_file() or archive.suffix!='.dump': parser.error('Existing custom-format dump required')
    env={k:v for k,v in os.environ.items() if not k.startswith(('PG','WB_','OZON_','YM_','AI_','CODEX_','PLATFORM_','TELEGRAM_'))
         and k not in ('DATABASE_URL','DEMO_DATABASE_URL','TEST_DATABASE_URL','P9_TEST_DATABASE_URL')}
    tables=['skus','product_cost_versions','marketplace_accounts','marketplace_offers','marketplace_sync_jobs','marketplace_facts','alembic_version']
    env.update(PYTHONDONTWRITEBYTECODE='1',LD_LIBRARY_PATH=str(args.library_path.resolve()),DEMO_MODE='false')
    report={'production_connected':False,'restored_data_tables':tables,'stopped':False}
    with TemporaryDirectory(prefix='codex-P9-postgres-',dir='/tmp') as directory:
        run=Path(directory); data=run/'data'; password=secrets.token_urlsafe(32)
        pwfile=run/'password'; pwfile.write_text(password); pwfile.chmod(0o600)
        with socket.socket() as sock: sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
        def command(name,argv,timeout=180):
            print(name,flush=True)
            with (run/(name+'.log')).open('w') as output:
                result=subprocess.run([str(a) for a in argv],cwd=root,env=env,stdout=output,stderr=subprocess.STDOUT,timeout=timeout)
            if result.returncode:
                # Local server logs contain no credentials; DB URLs never appear in commands.
                if name not in ('initdb','start'): print((run/(name+'.log')).read_text()[-12000:],flush=True)
                raise RuntimeError(f'{name} failed (exit {result.returncode})')
            if name in ('reconcile','postgres-checks','alembic-check'): print((run/(name+'.log')).read_text(),flush=True)
        try:
            command('initdb',[binary/'initdb','-D',data,'-U','p9_validator','--pwfile',pwfile,'--auth-host=scram-sha-256',
                '--auth-local=scram-sha-256','--no-locale','--encoding=UTF8','-L',args.pg_share.resolve()])
            pwfile.unlink()
            command('start',[binary/'pg_ctl','-D',data,'-l',run/'server.log','-o',
                f"-h 127.0.0.1 -p {port} -k '' -c jit=off -c max_connections=12 -c shared_buffers=32MB -c max_locks_per_transaction=1024 -c statement_timeout=120000",'-w','start'])
            env['PGPASSWORD']=password; common=['-h','127.0.0.1','-p',str(port),'-U','p9_validator']
            command('createdb',[binary/'createdb',*common,'slimteam_p9'])
            restore=[binary/'pg_restore',*common,'-d','slimteam_p9','--no-owner','--no-acl','--exit-on-error']
            command('restore-schema',[*restore,'--schema-only',archive])
            selected=[argument for table in tables for argument in ('-t',table)]
            command('restore-data',[*restore,'--data-only',*selected,archive],600)
            url=f'postgresql+psycopg://p9_validator:{password}@127.0.0.1:{port}/slimteam_p9'
            env.update(DATABASE_URL=url,P9_TEST_DATABASE_URL=url,P9_TEST_CLUSTER_DIR=str(data))
            command('upgrade',[sys.executable,'-m','alembic','upgrade','head'])
            command('alembic-check',[sys.executable,'-m','alembic','check'])
            command('reconcile',[sys.executable,'scripts/check_facts.py','--rebuild'],600)
            command('postgres-checks',[sys.executable,'-m','pytest','-q','-s','-p','no:cacheprovider',
                '--basetemp='+str(run/'pytest'),'tests/test_reports_v3_postgres.py'],300)
            report['passed']=True
        finally:
            if (data/'postmaster.pid').is_file(): command('stop',[binary/'pg_ctl','-D',data,'-m','fast','-w','stop'],60)
            report['stopped']=not (data/'postmaster.pid').exists()
    report['temporary_files_removed']=True
    print(json.dumps(report),flush=True)


if __name__=='__main__': main()
