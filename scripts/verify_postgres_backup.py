"""Restore a consistent fresh working backup in a NEW owned loopback cluster.

DATABASE_URL is read only. No target URL is accepted. Archive and report stay
local; off-server transport is an independently configured owner decision.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
from uuid import uuid4
import psycopg
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url, URL
from scripts.postgres_manifest import manifest, compare

ROOT=Path(__file__).resolve().parents[1]


def verify(args):
    source=make_url(os.environ['DATABASE_URL'])
    if source.drivername!='postgresql+psycopg' or source.query:
        raise ValueError('Explicit PostgreSQL connection without query overrides required')
    run_id=uuid4().hex
    run=ROOT/'artifacts/backups/verification'/run_id
    run.mkdir(parents=True,mode=0o700);run.chmod(0o700)
    data=run/'data';archive=run/'working.dump'
    binary=args.pg_bin.resolve()
    env={key:os.environ[key] for key in ('PATH','SystemRoot','WINDIR') if key in os.environ}
    if args.library_path: env['LD_LIBRARY_PATH']=str(args.library_path.resolve())
    username='foodautoteam_restore'
    password=secrets.token_urlsafe(32)
    password_file=run/'password';password_file.write_text(password);password_file.chmod(0o600)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    target=URL.create('postgresql+psycopg',username=username,password=password,host='127.0.0.1',port=port,database='postgres')
    report={'run_id':run_id,'status':'running','stage':'snapshot','source_read_only':True,
            'owned_data_directory':str(data.relative_to(ROOT)),'offsite_verified':False,
            'started_at':datetime.now(timezone.utc).isoformat(),'stopped':False}
    started=False

    def command(argv, settings=env, timeout=600):
        result=subprocess.run(list(map(str,argv)),env=settings,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
        if result.returncode: raise RuntimeError('PostgreSQL command failed; private output suppressed')
        return result.stdout

    try:
        # Export one source snapshot for BOTH pg_dump and the expected digest.
        # Marketplace workers keep running; their later commits cannot alter it.
        with psycopg.connect(host=source.host,port=source.port or 5432,user=source.username,
                password=source.password,dbname=source.database,connect_timeout=10,
                options='-c default_transaction_read_only=on') as source_db:
            with source_db.transaction():
                source_db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                snapshot=source_db.execute('SELECT pg_export_snapshot()').fetchone()[0]
                readonly=source.update_query_dict({'options':'-c default_transaction_read_only=on'})
                expected=manifest(readonly,snapshot_id=snapshot)
                fd=os.open(archive,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
                source_env=dict(env,PGPASSWORD=source.password or '',PGCONNECT_TIMEOUT='10',
                    PGOPTIONS='-c default_transaction_read_only=on')
                report['stage']='dump'
                command([binary/'pg_dump','--host',source.host,'--port',str(source.port or 5432),
                    '--username',source.username,'--dbname',source.database,'--no-password',
                    '--snapshot',snapshot,'--format=custom','--no-owner','--no-acl','--file',archive],source_env)
        with archive.open('rb') as stream: checksum=hashlib.file_digest(stream,'sha256').hexdigest()
        report.update(archive=str(archive.relative_to(ROOT)),bytes=archive.stat().st_size,sha256=checksum,
                      source_revision=expected['revision'])
        (run/'source-manifest.json').write_text(json.dumps(expected,indent=2))
        report['stage']='initialize_owned_cluster'
        initialize=[binary/'initdb','-D',data,'-U',username,'--pwfile',password_file,
            '--auth-host=scram-sha-256','--auth-local=scram-sha-256','--no-locale','--encoding=UTF8']
        if args.pg_share: initialize.extend(['-L',args.pg_share.resolve()])
        command(initialize,timeout=60);password_file.unlink()
        command([binary/'pg_ctl','-D',data,'-l',run/'server.log','-o',
            f"-h 127.0.0.1 -p {port} -k '' -c jit=off -c max_connections=10",'-w','start'],timeout=60)
        started=True
        target_env=dict(env,PGPASSWORD=password,PGCONNECT_TIMEOUT='10')
        report['stage']='restore'
        command([binary/'pg_restore','--host','127.0.0.1','--port',str(port),'--username',username,
            '--dbname','postgres','--no-password','--exit-on-error','--single-transaction',
            '--no-owner','--no-privileges',archive],target_env)
        report['stage']='verify_content'
        actual=manifest(target)
        report.update(compare(expected,actual))
        (run/'restored-manifest.json').write_text(json.dumps(actual,indent=2))
        engine=create_engine(target)
        try:
            with engine.connect() as db:
                if Path(db.scalar(text('SHOW data_directory'))).resolve()!=data.resolve():
                    raise RuntimeError('Unexpected restore data directory')
                names=list(db.scalars(text("SELECT DISTINCT event_object_table FROM information_schema.triggers WHERE action_timing='BEFORE' AND event_manipulation='UPDATE'")))
            checks=0
            for name in names:
                if name not in actual['tables'] or not actual['tables'][name]['rows']: continue
                # Identifier comes from the restored schema, never user input.
                with engine.connect() as db:
                    transaction=db.begin()
                    try:
                        db.execute(text('UPDATE "'+name.replace('"','""')+'" SET tenant_id=tenant_id'))
                    except Exception as error:
                        if 'append-only' not in str(error) and 'immutable' not in str(error):
                            raise RuntimeError('Unexpected immutable-history guard result') from None
                        checks+=1
                    else:
                        raise RuntimeError('Restored history accepted an update')
                    finally: transaction.rollback()
            report['populated_history_guards_verified']=checks
        finally: engine.dispose()
        # Rejected changes must not change even a single record in any table.
        compare(expected,manifest(target))
        report.update(status='passed',stage='verified',data_restored=True)
    except Exception as error:
        report.update(status='failed',failure_code=type(error).__name__)
    finally:
        password_file.unlink(missing_ok=True)
        if started or (data/'postmaster.pid').exists():
            pid=(data/'postmaster.pid').read_text().splitlines()
            if Path(pid[1]).resolve()!=data.resolve(): raise RuntimeError('Refusing to stop another data directory')
            command([binary/'pg_ctl','-D',data,'-m','fast','-w','stop'],timeout=60)
            report['stopped']=not (data/'postmaster.pid').exists()
        report['finished_at']=datetime.now(timezone.utc).isoformat()
        destination=run/'result.json';destination.write_text(json.dumps(report,indent=2));destination.chmod(0o600)
        print(json.dumps(report))
    return 0 if report['status']=='passed' and report['stopped'] else 1


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pg-bin',type=Path,required=True)
    parser.add_argument('--pg-share',type=Path)
    parser.add_argument('--library-path',type=Path)
    return verify(parser.parse_args())


if __name__=='__main__': raise SystemExit(main())
